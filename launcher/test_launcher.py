"""Tests for the wheel input and launch logic, with fake devices in place of a real wheel.

Run: .venv\\Scripts\\python -m unittest test_launcher
"""
import os
import sys
import tempfile
import types
import json
import unittest
import zipfile
from pathlib import Path
from unittest import mock
from dataclasses import replace

os.environ["SDL_VIDEODRIVER"] = "dummy"
import artwork  # noqa: E402
import crt  # noqa: E402
import mods  # noqa: E402
import spring as spring_mod  # noqa: E402
import updater  # noqa: E402
import wheel_launcher as wl  # noqa: E402


class FakeJoy:
    def __init__(self, iid, guid, axes=0, buttons=0, hats=0, rest=None):
        self.iid, self.guid = iid, guid
        self.axes = list(rest) if rest else [0.0] * axes
        self.buttons = [False] * buttons
        self.hats = [(0, 0)] * hats

    def get_instance_id(self): return self.iid
    def get_guid(self): return self.guid
    def get_name(self): return f"Fake {self.guid}"
    def get_numaxes(self): return len(self.axes)
    def get_numbuttons(self): return len(self.buttons)
    def get_numhats(self): return len(self.hats)
    def get_axis(self, i): return self.axes[i]
    def get_button(self, i): return self.buttons[i]
    def get_hat(self, i): return self.hats[i]


def make_pads(*joys):
    pads = wl.Pads()
    for j in joys:
        pads.by_iid[j.iid] = j
        pads.rest[j.iid] = list(j.axes)
    return pads


def run_learner(learner, frames=5, dt=0.05):
    for _ in range(frames):
        learner.update(dt)


class LearnTests(unittest.TestCase):
    def test_full_setup_with_wheel_and_separate_pedals(self):
        wheel = FakeJoy(1, "wheel", axes=1, buttons=12, hats=1)
        pedals = FakeJoy(2, "pedals", rest=[-1.0, -1.0])  # gas and brake rest at one end
        pads = make_pads(wheel, pedals)
        L = wl.Learner(pads)

        wheel.axes[0] = -0.8          # steer left
        run_learner(L, 1)
        self.assertEqual(L.result["steer"]["left_sign"], -1)
        self.assertEqual(L.result["steer"]["guid"], "wheel")
        wheel.axes[0] = 0.0           # back to centre
        run_learner(L, 1)
        self.assertEqual(L.current[0], "prev_tab")

        wheel.buttons[4] = True       # left paddle
        run_learner(L, 1)
        wheel.buttons[4] = False
        run_learner(L, 1)
        wheel.buttons[5] = True       # right paddle
        run_learner(L, 1)
        wheel.buttons[5] = False
        run_learner(L, 1)
        self.assertEqual(L.current[0], "select")

        pedals.axes[0] = 1.0          # floor the gas to start
        run_learner(L, 1)
        self.assertEqual(L.result["select"][0], {"kind": "axis", "guid": "pedals", "name": "Fake pedals",
                                                 "index": 0, "sign": 1, "rest": -1.0})
        pedals.axes[0] = -1.0
        run_learner(L, 1)

        wheel.buttons[7] = True       # menu
        run_learner(L, 1)
        wheel.buttons[7] = False
        run_learner(L, 1)
        self.assertEqual(L.current[0], "exit_combo")

        wheel.buttons[8] = True
        run_learner(L, 1)
        wheel.buttons[9] = True
        run_learner(L, 3)
        wheel.buttons[8] = False
        run_learner(L, 1)
        wheel.buttons[9] = False
        run_learner(L, 1)
        self.assertTrue(L.done)
        self.assertEqual([b["index"] for b in L.result["exit_combo"]], [8, 9])

        # The learned controls now drive the menu.
        mapper = wl.InputMapper(pads, wl.effective_bindings(L.result))
        self.assertEqual(mapper.poll(0.016), [])
        pedals.axes[0] = 1.0
        self.assertEqual(mapper.poll(0.016), ["select"])
        self.assertEqual(mapper.poll(0.016), [])   # held: no repeat for select
        pedals.axes[0] = -1.0
        wheel.buttons[5] = True
        self.assertEqual(mapper.poll(0.016), ["next_tab"])
        wheel.buttons[5] = False
        wheel.buttons[8] = wheel.buttons[9] = True
        self.assertTrue(mapper.combo_down())

    def test_steps_time_out_and_keep_defaults(self):
        pads = make_pads(FakeJoy(1, "wheel", axes=1, buttons=4))
        L = wl.Learner(pads)
        run_learner(L, int(wl.Learner.TIMEOUT / 0.5) * len(wl.LEARN_STEPS) + 5, dt=0.5)
        self.assertTrue(L.done)
        self.assertEqual(L.result, {})

    def test_button_held_at_step_start_is_ignored(self):
        wheel = FakeJoy(1, "wheel", axes=1, buttons=4)
        wheel.buttons[2] = True
        pads = make_pads(wheel)
        L = wl.Learner(pads)
        L.skip()  # to prev_tab with button 3 still held
        run_learner(L, 2)
        self.assertNotIn("prev_tab", L.result)


class MapperTests(unittest.TestCase):
    def test_steering_scrolls_faster_when_turned_further(self):
        wheel = FakeJoy(1, "wheel", axes=1, buttons=2)
        pads = make_pads(wheel)
        m = wl.InputMapper(pads, wl.effective_bindings({}))

        def count(angle, seconds=2.0):
            m.resync()
            wheel.axes[0] = 0.0
            m.poll(0.016)
            wheel.axes[0] = angle
            n = 0
            for _ in range(int(seconds / 0.016)):
                n += m.poll(0.016).count("right")
            return n

        gentle, hard = count(0.3), count(0.95)
        self.assertGreater(gentle, 2)
        self.assertGreater(hard, gentle * 2)
        wheel.axes[0] = -0.5
        self.assertEqual(m.poll(0.016), ["left"])

    def test_default_steer_ignores_pedals_resting_at_one_end(self):
        pedals = FakeJoy(2, "pedals", rest=[-1.0])
        pads = make_pads(pedals)
        m = wl.InputMapper(pads, wl.effective_bindings({}))
        for _ in range(100):
            self.assertEqual(m.poll(0.016), [])
        pedals.axes[0] = 1.0  # pressing the pedal doesn't scroll either
        self.assertEqual(m.poll(0.016), [])

    def test_dpad_always_navigates_and_repeats(self):
        wheel = FakeJoy(1, "wheel", buttons=8, hats=1)
        pads = make_pads(wheel)
        m = wl.InputMapper(pads, wl.effective_bindings({"prev_tab": [{"kind": "button", "guid": "wheel", "index": 7}]}))
        wheel.hats[0] = (1, 0)
        self.assertEqual(m.poll(0.016), ["right"])
        n = sum(m.poll(0.05).count("right") for _ in range(20))  # held for 1 s
        self.assertGreaterEqual(n, 4)
        wheel.hats[0] = (0, 1)
        self.assertEqual(m.poll(0.016), ["up"])
        wheel.hats[0] = (0, 0)
        wheel.buttons[7] = True
        self.assertEqual(m.poll(0.016), ["prev_tab"])


class BrowseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        wl.pygame.init()
        cls.app = wl.App(headless=True)

    def setUp(self):
        self.app.state, self.app.tab, self.app.sel, self.app.first_row = "browse", 0, {}, {}
        self.app.view = "grid"

    def test_grid_moves_by_rows_and_scrolls(self):
        app = self.app
        n = len(app.tab_games())
        app.browse_action("down")
        self.assertEqual(app.sel[0], wl.COLS)
        for _ in range(3):
            app.browse_action("down")
        self.assertEqual(app.sel[0], 4 * wl.COLS)
        self.assertEqual(app.first_row[0], 4 - wl.ROWS_VISIBLE + 1)  # scrolled to keep it in view
        app.browse_action("up")
        self.assertEqual(app.sel[0], 3 * wl.COLS)
        app.sel[0] = n - 2
        app.browse_action("right")
        app.browse_action("right")  # steering wraps from the last game to the first
        self.assertEqual(app.sel[0], 0)
        self.assertEqual(app.first_row[0], 0)

    def test_down_into_a_shorter_last_row_goes_to_the_last_game(self):
        app = self.app
        games = list(app.config.games)
        n = 2 * wl.COLS + 2  # a last row of 2 under two full rows
        app.config.games = games[:n]
        try:
            app.sel[0] = 2 * wl.COLS - 1  # end of the row above the last
            app.browse_action("down")
            self.assertEqual(app.sel[0], n - 1)
        finally:
            app.config.games = games

    def test_carousel_uses_up_down_for_systems(self):
        app = self.app
        app.toggle_view()
        self.assertEqual(app.view, "carousel")
        app.browse_action("down")
        self.assertEqual(app.tab, 1)
        app.browse_action("up")
        self.assertEqual(app.tab, 0)
        app.toggle_view()
        self.assertEqual(app.view, "grid")


class BuildChoiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        wl.pygame.init()
        cls.app = wl.App(headless=True)

    def tearDown(self):
        self.app.builds, self.app.notice, self.app.state = {}, None, "browse"

    def select(self, game_id):
        app = self.app
        app.tab = 0
        app.sel[0] = [g.id for g in app.tab_games()].index(game_id)
        return app.current_game()

    def labels(self):
        return [label for label, _ in self.app.menu_items()]

    def test_stock_by_default_and_the_fork_from_the_menu(self):
        app = self.app
        g = self.select("scud")
        self.assertEqual(app.effective(g).emulator, "supermodel")
        self.assertIsNone(app.effective(g).extra_args)
        self.assertIn("Version: Stock", self.labels())
        app.state = "menu"
        app.cycle_version()
        e = app.effective(g)
        self.assertEqual((e.emulator, e.extra_args, e.ffb), ("supermodel-ffb", ["-ffb-scud-enhanced"], "enhanced"))
        self.assertIn("direct-drive", " ".join(app.notice[1]))  # the author's note is shown
        app.key_actions = ["select"]
        app.update(0)
        self.assertIsNone(app.notice)
        self.assertEqual(app.state, "menu")
        app.cycle_version()  # the port
        e = app.effective(g)
        self.assertEqual((e.emulator, e.exe, e.extra_args, e.rom), (None, "PC/ScudRace/scudrace.exe", None, None))
        self.assertEqual(e.source, "scud-port")
        self.assertIn("Open its project page", self.labels())
        self.assertIsNone(app.notice)
        app.cycle_version()  # back to stock
        self.assertEqual(app.builds, {})

    def test_one_build_for_every_supermodel_game(self):
        app = self.app
        self.select("daytona")
        app.cycle_version()  # daytona: Stock > FFB build > recomp > reModel
        self.assertEqual(app.version_of(app.current_game()), "supermodel-ffb")
        app.version_for_all()
        supermodel = [g for g in app.config.games if g.emulator == "supermodel"]
        self.assertEqual(len(supermodel), 12)
        self.assertTrue(all(app.version_of(g) == "supermodel-ffb" for g in supermodel))
        self.assertEqual(app.effective(next(g for g in supermodel if g.id == "stcc")).extra_args, None)
        tp = next(g for g in app.config.games if g.id == "wmmt5dxp")
        self.assertEqual(app.version_of(tp), wl.MAIN)
        self.select(tp.id)
        self.assertFalse(any(label.startswith("Version") for label in self.labels()))

    def test_a_port_version_and_its_update_button(self):
        app = self.app
        g = self.select("srally2")
        app.set_version([g], "native")
        e = app.effective(g)
        self.assertEqual(e.exe, "PC/NicoLauncher/projects/segarally2/SegaRally2.exe")
        self.assertEqual(app.version_label(g), "Sega Rally 2 Native (snicolast)")
        src = app.source_of(g)
        self.assertEqual(src.kind, "build")
        app.available = {src.id: updater.Result(src, "available", "", "ee975a0", "1234567", updater.Release("1234567"))}
        try:
            self.assertIn("Update Sega Rally 2 Native to 1234567", self.labels())
            self.assertIn("Install all updates (1)", self.labels())
        finally:
            app.available = {}

    def test_super3dx_regions(self):
        game = self.select("wmmt3dxp")
        port = next(g for _, _, g in wl.game_versions(game, self.app.config.emulators)
                    if g.source == "super3dxplus")
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(wl, "APP_DIR", Path(folder)):
            self.assertIsNone(wl.plan_launch(port, {}).cmd)
            for region in ("Export", "Japan", "JP"):
                exe = Path(folder) / "PC" / "Super3DXPlus" / ("Super3DXPlus-" + region) / "super3dx.exe"
                exe.parent.mkdir(parents=True)
                exe.touch()
                plan = wl.plan_launch(port, {})
                self.assertEqual(plan.cmd, [str(exe)])
                self.assertEqual(plan.cwd, exe.parent)

    def test_a_version_that_can_start_stands_in(self):
        app = self.app
        g = self.select("wmmt3dxp")
        app.fallback = {"wmmt3dxp": "super3dx"}
        try:
            self.assertEqual(app.effective(g).exe, "PC/Super3DXPlus/Super3DXPlus-JP/super3dx.exe")
            app.set_version([g], wl.MAIN)  # chosen on purpose: kept, even though it can't start
            self.assertEqual(app.builds, {"wmmt3dxp": wl.MAIN})
            self.assertEqual(app.effective(g).emulator, "teknoparrot")
        finally:
            app.fallback = {}

    def test_a_game_can_default_to_a_port(self):
        app = self.app
        g = self.select("mkgp2")
        self.assertEqual(app.version_of(g), "opengp")
        app.set_version([g], wl.MAIN)  # TeknoParrot, on purpose
        self.assertEqual(app.builds, {"mkgp2": wl.MAIN})
        self.assertEqual(app.effective(g).emulator, "teknoparrot")
        app.set_version([g], "opengp")  # back to the default: nothing to keep
        self.assertEqual(app.builds, {})

    def test_every_version_is_well_formed(self):
        app = self.app
        for g in app.config.games:
            for vid, label, e in app.versions(g):
                self.assertTrue(label, g.id)
                self.assertIn(e.ffb, wl.FFB_LABELS, f"{g.id} {vid}")
                self.assertTrue(e.exe or e.url or e.emulator in app.config.emulators, f"{g.id} {vid}")
                if e.source:
                    self.assertIn(e.source, app.sources, f"{g.id} {vid}")
                wl.plan_launch(e, app.config.emulators)  # never raises


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "roms").mkdir()
        self.exe = self.tmp / "Supermodel.exe"
        self.exe.write_bytes(b"")
        self.emus = {"supermodel": {"name": "Supermodel", "exe": str(self.exe), "romdir": "roms",
                                    "check_rom": True, "args": ["{rom_file}", "-fullscreen"]}}

    def test_ready_when_exe_and_rom_exist(self):
        (self.tmp / "roms" / "scud.zip").write_bytes(b"")
        g = wl.Game(id="scud", title="Scud Race", system="model3", emulator="supermodel", rom="scud")
        p = wl.plan_launch(g, self.emus)
        self.assertTrue(p.ready, p.problem)
        self.assertEqual(p.cmd, [str(self.exe), str(self.tmp / "roms" / "scud.zip"), "-fullscreen"])
        self.assertEqual(p.cwd, self.tmp)

    def test_extra_args_follow_the_emulators(self):
        (self.tmp / "roms" / "scud.zip").write_bytes(b"")
        g = wl.Game(id="scud", title="Scud Race", system="model3", emulator="supermodel", rom="scud",
                    extra_args=["-ffb-scud-enhanced", "-game={rom}"])
        self.assertEqual(wl.plan_launch(g, self.emus).cmd[2:], ["-fullscreen", "-ffb-scud-enhanced", "-game=scud"])

    def test_missing_rom_and_missing_exe(self):
        g = wl.Game(id="eca", title="ECA", system="model3", emulator="supermodel", rom="eca")
        plan = wl.plan_launch(g, self.emus)
        self.assertIn("Missing eca.zip: put it in", plan.problem)
        self.assertEqual([n for n, _ in plan.missing], ["eca.zip"])
        self.emus["supermodel"]["exe"] = str(self.tmp / "nope.exe")
        self.assertIn("Supermodel not found", wl.plan_launch(g, self.emus).problem)

    def test_port_without_exe_offers_its_page(self):
        g = wl.Game(id="rush", title="Rush", system="pc", exe="", url="https://example.invalid/")
        p = wl.plan_launch(g, self.emus)
        self.assertFalse(p.ready)
        self.assertEqual(p.url, "https://example.invalid/")

    def test_shipped_config_loads(self):
        cfg = wl.load_config()
        ids = [g.id for g in cfg.games]
        self.assertEqual(len(ids), len(set(ids)), "duplicate game ids")
        systems = {s["id"] for s in cfg.systems}
        for g in cfg.games:
            self.assertIn(g.system, systems)
            self.assertIn(g.ffb, wl.FFB_LABELS)
            if g.emulator:
                self.assertIn(g.emulator, cfg.emulators)



class TeknoParrotPathTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = Path(tempfile.mkdtemp())
        self.games = self.tmp / "ROMs" / "teknoparrot"
        (self.games / "Rally & Co [TP]" / "Rally").mkdir(parents=True)
        (self.games / "Rally & Co [TP]" / "Rally" / "Rally.exe").write_bytes(b"")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_moved_game_path_is_found_again(self):
        prof = self.tmp / "SR3.xml"
        prof.write_bytes(b"\xef\xbb\xbf<GameProfile>\r\n  <GamePath>Q:\\Old Place\\roms\\Rally &amp; Co [TP]\\Rally\\Rally.exe</GamePath>\r\n"
                         b"  <Other>Q:\\Nowhere\\x.dll</Other>\r\n</GameProfile>")
        changes = wl.fix_profile_paths(prof, self.games)
        self.assertEqual(len(changes), 1)
        raw = prof.read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))  # BOM kept
        text = raw.decode("utf-8-sig")
        self.assertIn(f"<GamePath>{self.games}\\Rally &amp; Co [TP]\\Rally\\Rally.exe</GamePath>", text)
        self.assertIn("<Other>Q:\\Nowhere\\x.dll</Other>", text)  # nothing to find: left alone
        self.assertIn("\r\n", text)
        self.assertEqual(wl.fix_profile_paths(prof, self.games), [])  # second run: nothing to do

    def test_scan_folders_point_at_the_games_folder(self):
        st = self.tmp / "ParrotData.xml"
        st.write_text("<ParrotData><RomScanDirectories><string>Q:\\Gone</string></RomScanDirectories><X/></ParrotData>",
                      encoding="utf-8")
        self.assertTrue(wl.fix_scan_dirs(st, self.games))
        self.assertIn(f"<RomScanDirectories><string>{self.games}</string></RomScanDirectories><X/>", st.read_text("utf-8"))
        self.assertEqual(wl.fix_scan_dirs(st, self.games), [])


def make_zip(path: Path, files: dict) -> Path:
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return path


class UpdaterTests(unittest.TestCase):
    def setUp(self):
        self.app = Path(tempfile.mkdtemp())
        self.emu = self.app / "Emulators" / "Emu"
        (self.emu / "Config").mkdir(parents=True)
        (self.emu / "emu.exe").write_bytes(b"old exe")
        (self.emu / "same.txt").write_bytes(b"same")
        (self.emu / "Config" / "emu.ini").write_bytes(b"[ Global ]\r\nVolume = 30\r\n")
        self.state = self.app / "updates.json"
        self.state.write_text(json.dumps({"emu": {"tag": "v1"}}), encoding="utf-8")
        self.src = {"id": "emu", "name": "Emu", "repo": "someone/emu", "asset": r"windows\.zip$",
                    "dir": "Emulators/Emu", "keep": ["Config/emu.ini"], "merge_ini": ["Config/emu.ini"],
                    "skip": ["*.cmd"]}
        self.zip = make_zip(self.app / "release.zip", {
            "emu-v2/emu.exe": b"new exe", "emu-v2/same.txt": b"same", "emu-v2/Run.cmd": b"x",
            "emu-v2/Config/new.xml": b"<games/>",
            "emu-v2/Config/emu.ini": "[ Global ]\nVolume = 100\nFFB = true\n\n; the new game\n[ scud ]\nDrift = 100\n"})
        self.fetched = []

    def releases(self, tag="v2"):
        return lambda url: [
            {"tag_name": "v3-beta", "prerelease": True, "assets": [{"name": "emu-windows.zip", "size": 1,
                                                                   "browser_download_url": "beta"}]},
            {"tag_name": tag, "prerelease": False, "assets": [
                {"name": "emu-linux.tar.gz", "size": 1, "browser_download_url": "linux"},
                {"name": "emu-windows.zip", "size": self.zip.stat().st_size, "browser_download_url": "win"}]}]

    def fetch(self, url, dest, size=0, progress=None):
        self.fetched.append(url)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(self.zip.read_bytes())

    def run_updates(self, tag="v2"):
        return updater.run_updates([self.src], self.app, self.state, get_json=self.releases(tag), fetch=self.fetch)

    def test_startup_cache_expires_and_force_bypasses(self):
        get = mock.Mock(side_effect=self.releases("v1"))
        with mock.patch.object(updater.time, "time") as now:
            for stamp, force, calls in [(100, False, 1), (101, False, 1), (21700, False, 2), (21701, True, 3)]:
                now.return_value = stamp
                r, = updater.run_updates([self.src], self.app, self.state, get_json=get, startup=True, force=force)
                self.assertEqual(r.action, "current")
                self.assertEqual(get.call_count, calls)

    def test_startup_cache_rechecks_changes_and_errors(self):
        src = updater.Source.from_dict(dict(self.src, mode="ask"))
        state = updater.load_state(self.state)
        get = mock.Mock(side_effect=[self.releases("v1")(""), OSError("403"), self.releases("v2")("")])
        self.assertEqual(updater.check(src, self.app, state, get, startup=True).action, "current")
        state["emu"]["tag"] = "v0"
        self.assertEqual(updater.check(src, self.app, state, get, startup=True).action, "failed")
        self.assertEqual(updater.check(src, self.app, state, get, startup=True).action, "available")

    def test_new_release_is_laid_over_the_folder(self):
        (r,) = self.run_updates()
        self.assertEqual(r.action, "updated", r.detail)
        self.assertEqual(self.fetched, ["win"])  # not the pre-release, not the Linux build
        self.assertEqual((self.emu / "emu.exe").read_bytes(), b"new exe")
        self.assertEqual((self.emu / "Config" / "new.xml").read_bytes(), b"<games/>")
        self.assertFalse((self.emu / "Run.cmd").exists())
        ini = (self.emu / "Config" / "emu.ini").read_bytes().decode()
        self.assertIn("Volume = 30", ini)  # yours kept
        self.assertNotIn("Volume = 100", ini)
        self.assertIn("FFB = true", ini)  # the new key, in its section
        self.assertLess(ini.index("FFB = true"), ini.index("[ scud ]"))
        self.assertIn("; the new game\r\n[ scud ]\r\nDrift = 100\r\n", ini)
        backup = self.app / "Updates" / "backup" / "emu" / "v1"
        self.assertEqual((backup / "emu.exe").read_bytes(), b"old exe")
        self.assertIn("Volume = 30", (backup / "Config" / "emu.ini").read_text())
        self.assertFalse((backup / "same.txt").exists())
        self.assertEqual(json.loads(self.state.read_text())["emu"]["tag"], "v2")
        self.assertFalse((self.app / "Updates" / "downloads" / "emu-windows.zip").exists())
        (again,) = self.run_updates()
        self.assertEqual(again.action, "current")
        self.assertEqual(self.fetched, ["win"])

    def test_failure_puts_back_what_was_changed(self):
        (self.emu / "same.txt").unlink()
        (self.emu / "same.txt").mkdir()  # a folder where the release has a file: copying it fails
        (r,) = self.run_updates()
        self.assertEqual(r.action, "failed")
        self.assertEqual((self.emu / "emu.exe").read_bytes(), b"old exe")
        self.assertFalse((self.emu / "Config" / "new.xml").exists())
        self.assertEqual(json.loads(self.state.read_text())["emu"]["tag"], "v1")

    def test_an_emulator_that_is_not_there_is_never_downloaded_unasked(self):
        self.src.update(dir="Emulators/NotHere")  # mode "auto"
        (r,) = self.run_updates()
        self.assertEqual((r.action, self.fetched), ("not installed", []))

    def test_only_if_installed(self):
        self.src.update(dir="PC/Port", only_if_installed=True)
        (r,) = self.run_updates()
        self.assertEqual(r.action, "not installed")
        (self.app / "PC" / "Port").mkdir(parents=True)
        (self.app / "PC" / "Port" / "port.exe").write_bytes(b"x")
        self.state.write_text("{}", encoding="utf-8")
        (r,) = self.run_updates()
        self.assertEqual(r.action, "adopted")  # recorded, nothing downloaded
        self.assertEqual(self.fetched, [])
        (r,) = self.run_updates("v3")
        self.assertEqual(r.action, "updated")

    def test_offline_is_quiet(self):
        def offline(url):
            raise OSError("no network")
        (r,) = updater.run_updates([self.src], self.app, self.state, get_json=offline, fetch=self.fetch)
        self.assertEqual(r.action, "failed")
        self.assertIn("reach GitHub", r.detail)

    def test_merge_ini_without_news_changes_nothing(self):
        mine = "; mine\n[ A ]\nX = 1\n\n[ B ]\nY = 2\n"
        self.assertEqual(updater.merge_ini(mine, "[ A ]\nX = 5\n[ B ]\nY = 9\n"), mine)

    def test_shipped_update_sources_are_valid(self):
        cfg = wl.load_config()
        ids = [u["id"] for u in cfg.updates]
        self.assertEqual(len(ids), len(set(ids)))
        for u in cfg.updates:
            src = updater.Source.from_dict(u)
            self.assertRegex(src.repo, r"^[\w.-]+/[\w.-]+$")
            __import__("re").compile(src.asset)

    def test_ask_mode_reports_and_force_installs(self):
        self.src["mode"] = "ask"
        (r,) = self.run_updates()
        self.assertEqual((r.action, r.old_tag, r.new_tag), ("available", "v1", "v2"))
        self.assertEqual(self.fetched, [])
        self.assertEqual((self.emu / "emu.exe").read_bytes(), b"old exe")
        (r,) = updater.run_updates([self.src], self.app, self.state, get_json=self.releases(), fetch=self.fetch,
                                   force=True)
        self.assertEqual(r.action, "updated")
        self.assertEqual((self.emu / "emu.exe").read_bytes(), b"new exe")

    def test_fresh_install_copies_the_roms_in(self):
        rom = self.app / "ROMs" / "model3" / "scud.zip"
        rom.parent.mkdir(parents=True)
        rom.write_bytes(b"rom")
        self.src.update(dir="PC/Port", mode="ask", exe="emu.exe", needs=[{"from": "ROMs/model3/scud.zip", "to": "scud.zip"}])
        src = updater.Source.from_dict(self.src)
        state = {}
        r = updater.apply(src, updater.latest_release(src, self.releases()), self.app, state, fetch=self.fetch)
        self.assertEqual(r.action, "installed", r.detail)
        self.assertEqual((self.app / "PC" / "Port" / "scud.zip").read_bytes(), b"rom")
        self.assertEqual(state["emu"]["tag"], "v2")

    def test_a_copy_found_installed_is_dated_by_its_exe(self):
        import os
        port = self.app / "PC" / "Port"
        port.mkdir(parents=True)
        (port / "emu.exe").write_bytes(b"x")
        built = __import__("datetime").datetime(2026, 11, 7, 22, 0).timestamp()
        os.utime(port / "emu.exe", (built, built))
        self.src.update(dir="PC/Port", mode="ask", exe="emu.exe")
        self.state.write_text("{}", encoding="utf-8")
        rels = [{"tag_name": t, "published_at": d, "assets": [{"name": "emu-windows.zip", "size": 1,
                                                                 "browser_download_url": t}]}
                for t, d in (("0.0.17", "2026-11-30T01:00:00Z"), ("0.0.16", "2026-11-07T21:39:37Z"),
                             ("0.0.15", "2026-11-01T02:00:00Z"))]
        (r,) = updater.run_updates([self.src], self.app, self.state, get_json=lambda url: rels, fetch=self.fetch)
        self.assertEqual((r.action, r.old_tag, r.new_tag), ("available", "0.0.16", "0.0.17"))
        self.assertEqual(json.loads(self.state.read_text())["emu"]["tag"], "0.0.16")

    def test_the_exe_checksum_beats_the_date(self):
        import zlib
        exe = self.app / "port.exe"
        exe.write_bytes(b"build 17")
        now = __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
        rels = [updater.Release(t, "p.zip", t, 10, (now - __import__("datetime").timedelta(hours=h)).isoformat())
                for t, h in (("0.0.17", 1), ("0.0.16", 3))]
        crcs = {"0.0.17": zlib.crc32(b"build 17"), "0.0.16": 1}
        self.assertEqual(updater.guess_installed(rels, exe, lambda r, name: crcs[r.tag]).tag, "0.0.17")
        self.assertEqual(updater.guess_installed(rels, exe, lambda r, name: None).tag, "0.0.16")  # by date

    def test_nicolauncher_compares_commits(self):
        game = self.app / "PC" / "Nico" / "projects" / "sr2"
        (game / "save" / "update").mkdir(parents=True)
        (game / "save" / "update" / "version.txt").write_text("abc1234def\nmore\n", encoding="utf-8")
        src = updater.Source.from_dict(dict(id="sr2", name="SR2", kind="nicolauncher", repo="a/b",
                                            dir="PC/Nico/projects/sr2", version_file="save/update/version.txt",
                                            launcher="PC/Nico/NicoLauncher.exe", mode="ask"))
        same = updater.check(src, self.app, {}, get_json=lambda url: {"sha": "abc1234def" + "0" * 30})
        self.assertEqual(same.action, "current")
        newer = updater.check(src, self.app, {}, get_json=lambda url: {"sha": "fff" + "0" * 37})
        self.assertEqual((newer.action, newer.old_tag, newer.new_tag), ("available", "abc1234", "fff0000"))
        started = []
        r = updater.apply(src, newer.release, self.app, {}, launch=lambda cmd, **kw: started.append(cmd))
        self.assertEqual(r.action, "failed")  # no NicoLauncher.exe
        (self.app / "PC" / "Nico" / "NicoLauncher.exe").write_bytes(b"")
        r = updater.apply(src, newer.release, self.app, {}, launch=lambda cmd, **kw: started.append(cmd))
        self.assertEqual(r.action, "started")
        self.assertTrue(started[0][0].endswith("NicoLauncher.exe"))


    def test_a_build_tool_with_a_json_record(self):
        d = self.app / "PC" / "S3"
        (d / ".super3dx").mkdir(parents=True)
        (d / ".super3dx" / "update.json").write_text(json.dumps({"commit": "8172c69abc"}), encoding="utf-8")
        src = updater.Source.from_dict(dict(id="s3", name="S3", kind="build", repo="a/b", dir="PC/S3",
                                            version_file=".super3dx/update.json", version_key="commit",
                                            launcher="PC/S3/setup.bat", mode="ask"))
        self.assertEqual(updater.check(src, self.app, {}, get_json=lambda u: {"sha": "8172c69abc" + "0" * 30}).action,
                         "current")
        self.assertEqual(updater.check(src, self.app, {}, get_json=lambda u: {"sha": "1" * 40}).action, "available")

    def test_a_web_page_source(self):
        d = self.app / "PC" / "R" / "share" / "doc"
        d.mkdir(parents=True)
        (d / "README.txt").write_text("Release 0.7.1 includes the following changes:", encoding="utf-8")
        (self.app / "PC" / "R" / "bin").mkdir()
        (self.app / "PC" / "R" / "bin" / "r.exe").write_bytes(b"")
        src = updater.Source.from_dict(dict(id="r", name="R", kind="web", repo="x/y", dir="PC/R", exe="bin/r.exe",
                                            page="https://example.invalid/", mode="ask",
                                            page_regex=r"r-(\d+\.\d+(?:\.\d+)?)-windows",
                                            version_file="share/doc/README.txt",
                                            version_regex=r"Release (\d+\.\d+(?:\.\d+)?) includes"))
        page = lambda new: (lambda url: f'<a href="/r-{new}-windows.exe"> <a href="/r-0.6.0-windows.exe">')
        self.assertEqual(updater.check(src, self.app, {}, get_text=page("0.7.1")).action, "current")
        r = updater.check(src, self.app, {}, get_text=page("0.10.0"))
        self.assertEqual((r.action, r.old_tag, r.new_tag), ("available", "0.7.1", "0.10.0"))
        opened = []
        self.assertEqual(updater.apply(src, r.release, self.app, {}, opener=opened.append).action, "started")
        self.assertEqual(opened, ["https://example.invalid/"])



class ModsTests(unittest.TestCase):
    REL = "https://api.github.com/repos/a/game/releases/latest"

    def setUp(self):
        self.app = Path(tempfile.mkdtemp())
        self.game = self.app / "PC" / "Game"
        (self.game / "Mods" / "Maps" / "ENNA").mkdir(parents=True)
        (self.game / "Mods" / "Maps" / "ENNA" / "course.id").write_text("old")
        (self.game / "data").mkdir()
        (self.game / "data" / "version.txt").write_text("0.3.95-community-replays.68\n")
        (self.game / "game.exe").write_bytes(b"")
        self.src = updater.Source.from_dict(dict(
            id="g", name="Game", repo="a/game", dir="PC/Game", mode="ask", exe="game.exe", only_if_installed=True,
            asset=r"-Windows-x64\.zip$", version_file="data/version.txt", self_update="Choose Update in the game",
            mods={"dir": "Mods/Maps", "asset": r"^Track-(.+)\.zip$", "gamebanana": 7}))
        self.sums = "aaa  Track-ENNA.zip\nbbb  Track-HAKONE.zip\n"

    def get_json(self, url):
        if url == self.REL:
            return {"assets": [{"name": n, "browser_download_url": "rel/" + n, "size": 10}
                               for n in ("Track-ENNA.zip", "Track-HAKONE.zip", "SHA256SUMS.txt")]}
        if "/Mod/Index" in url:
            return {"_aRecords": [{"_idRow": 1, "_sModelName": "Mod", "_sName": "Enna (GB)"},
                                  {"_idRow": 2, "_sModelName": "Mod", "_sName": "Akina Snow"}]}
        if "/Mod/1/" in url:
            return {"_aFiles": [{"_idRow": 11, "_sFile": "enna.zip", "_nFilesize": 5, "_sDownloadUrl": "gb/11"}]}
        if "/Mod/2/" in url:
            return {"_aFiles": [{"_idRow": 21, "_sFile": "akina.zip", "_nFilesize": 5, "_sDownloadUrl": "gb/21",
                                 "_sMd5Checksum": "m1"}]}
        if "/releases" in url:
            return [{"tag_name": "v0.3.95-community-replays.69", "assets": [
                {"name": "G-0.3.95.69-Windows-x64.zip", "browser_download_url": "x", "size": 1}]}]
        raise AssertionError(url)

    def listing(self, url, size):
        self.listed.append(url)
        return {"gb/11": ["Mods/Maps/ENNA/course.id"], "gb/21": ["Mods/Maps/AKINA_SNOW/course.id",
                                                                 "Mods/Maps/AKINA_SNOW/road.bin"]}[url]

    def check(self, state):
        self.listed = []
        return mods.check(self.src, self.app, state, self.get_json, lambda url: self.sums, self.listing)

    def test_finds_new_mods_and_adopts_what_is_there(self):
        state = {}
        st = self.check(state)
        self.assertEqual(st.installed, ["ENNA"])
        self.assertEqual([(m.folder, m.origin) for m in st.new], [("AKINA_SNOW", "gamebanana"), ("HAKONE", "release")])
        self.assertEqual(state["mods:g"]["installed"]["ENNA"]["ver"], "aaa")  # the release's, not GameBanana's
        self.assertEqual(self.check(state).updates, [])
        self.assertEqual(self.listed, [])  # GameBanana zips are listed once
        self.sums = "ccc  Track-ENNA.zip\n"
        self.assertEqual([m.folder for m in self.check(state).updates], ["ENNA"])
        real = self.get_json
        self.get_json = lambda url: (_ for _ in ()).throw(OSError("403")) if url == self.REL else real(url)
        st = self.check(state)  # GitHub refuses: GameBanana's ENNA is not taken for an update of the release's
        self.assertEqual((st.updates, bool(st.failed)), ([], True))

    def test_installs_from_either_layout(self):
        state = {}
        st = self.check(state)

        def fetch(url, dest, size, progress):
            dest.parent.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(dest, "w") as z:
                if url == "gb/21":
                    z.writestr("Mods/Maps/AKINA_SNOW/course.id", "12")
                else:
                    z.writestr("HAKONE/course.id", "13")

        for m in st.new:
            mods.install(m, self.src, self.app, state, fetch=fetch)
        maps = self.game / "Mods" / "Maps"
        self.assertEqual(sorted(p.name for p in maps.iterdir()), ["AKINA_SNOW", "ENNA", "HAKONE"])
        self.assertEqual((maps / "AKINA_SNOW" / "course.id").read_text(), "12")
        self.assertEqual(self.check(state).new, [])
        self.sums = "ccc  Track-ENNA.zip\nbbb  Track-HAKONE.zip\n"
        enna = self.check(state).updates[0]
        mods.install(enna, self.src, self.app, state,
                     fetch=lambda url, dest, size, progress: zipfile.ZipFile(dest, "w").writestr("ENNA/course.id", "new"))
        self.assertEqual((maps / "ENNA" / "course.id").read_text(), "new")
        self.assertEqual(self.check(state).updates, [])

    def test_game_version_from_its_file_and_updated_in_the_game(self):
        r = updater.check(self.src, self.app, {}, get_json=self.get_json)
        self.assertEqual((r.action, r.old_tag), ("available", "0.3.95-community-replays.68"))
        started = []
        r = updater.apply(self.src, r.release, self.app, {}, launch=lambda cmd, cwd: started.append(cmd))
        self.assertEqual((r.action, r.detail), ("started", "Choose Update in the game"))
        self.assertEqual(started, [[str(self.game.resolve() / "game.exe")]])
        (self.game / "data" / "version.txt").write_text("0.3.95-community-replays.69")
        self.assertEqual(updater.check(self.src, self.app, {}, get_json=self.get_json).action, "current")


class MultiplayerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        wl.pygame.init()
        cls.app = wl.App(headless=True)

    def tearDown(self):
        self.app.builds = {}

    def test_each_version_says_its_own(self):
        app, emus = self.app, self.app.config.emulators
        g = next(g for g in app.config.games if g.id == "ridgera2")
        by_id = {vid: wl.multiplayer_of(e, emus) for vid, _, e in wl.game_versions(g, emus)}
        self.assertEqual(by_id["main"], {"online": "up to 8"})
        self.assertEqual(by_id["mame"], {})  # not the main entry's, carried over
        self.assertEqual(app.multiplayer(g), {"online": "up to 8"})
        app.builds["ridgera2"] = "mame"
        self.assertEqual(app.multiplayer(g), {})
        self.assertEqual([label for label, _ in app.multiplayer_anywhere(g)], ["Ridge Racer Collection (wanszai)"])

    def test_the_multiplayer_tab(self):
        app = self.app
        app.tab = [t["id"] for t in app.tabs].index("multi")
        ids = [g.id for g in app.tab_games()]
        self.assertIn("raverace", ids)
        self.assertIn("scud", ids)  # through its port
        self.assertNotIn("f355", ids)
        app.tab = 0

    def test_teknoparrot_online_from_its_profile(self):
        root = Path(tempfile.mkdtemp())
        (root / "TP" / "GameProfiles").mkdir(parents=True)
        (root / "TP" / "GameProfiles" / "A.xml").write_text("<GameProfile><HasTpoSupport>true</HasTpoSupport>")
        (root / "TP" / "GameProfiles" / "B.xml").write_text("<GameProfile><HasTpoSupport>false</HasTpoSupport>")
        emus = {"teknoparrot": {"exe": "TP/TeknoParrotUi.exe"}}
        with mock.patch.object(wl, "APP_DIR", root):
            a = wl.Game(id="a", title="A", system="teknoparrot", emulator="teknoparrot", rom="A.xml")
            b = wl.Game(id="b", title="B", system="teknoparrot", emulator="teknoparrot", rom="B.xml")
            self.assertEqual(wl.multiplayer_of(a, emus), {"online": "TeknoParrot Online"})
            self.assertEqual(wl.multiplayer_of(b, emus), {})
            mine = replace(b, multiplayer={"local": "LAN"})
            self.assertEqual(wl.multiplayer_of(mine, emus), {"local": "LAN"})  # what launcher.json says comes first



class PortRomTests(unittest.TestCase):
    """A port's own ROM files, as its project lists them."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "Port" / "roms").mkdir(parents=True)
        (self.root / "Port" / "game.exe").write_bytes(b"")
        self.patch = mock.patch.object(wl, "APP_DIR", self.root)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def game(self, roms):
        return wl.Game(id="g", title="G", system="pc", exe="Port/game.exe", url="https://example.org", roms=roms)

    def test_names_what_is_missing_and_where_it_goes(self):
        (self.root / "Port" / "roms" / "raverace.zip").write_bytes(b"")
        plan = wl.plan_launch(self.game([{"file": "roms/raverace.zip", "what": "Rave Racer"},
                                         {"file": "roms/namcoc74.zip", "what": "the C74 program"},
                                         {"file": "roms/extra.zip", "what": "adds a track", "optional": True}]),
                              {})
        self.assertFalse(plan.ready)
        self.assertEqual(plan.missing, [("namcoc74.zip", "the C74 program")])
        self.assertEqual(plan.problem, "Missing namcoc74.zip: put it in Port/roms")
        self.assertEqual(plan.optional, [("extra.zip", "adds a track")])

    def test_either_file_will_do_and_optional_ones_do_not_stop_it(self):
        (self.root / "Port" / "roms" / "b.chd").write_bytes(b"")
        plan = wl.plan_launch(self.game([{"file": "roms/a.chd|roms/b.chd", "what": "the disc"},
                                         {"file": "roms/extra.zip", "what": "adds a track", "optional": True},
                                         {"what": "asked for by its own setup", "check": False}]), {})
        self.assertTrue(plan.ready)
        self.assertEqual(plan.optional, [("extra.zip", "adds a track")])
        both = wl.plan_launch(self.game([{"file": "roms/x.chd|roms/y.chd", "what": "the disc"}]), {})
        self.assertEqual(both.missing, [("x.chd or y.chd", "the disc")])

    def test_a_port_not_installed_says_what_it_will_need(self):
        g = replace(self.game([{"what": "your srally2.zip", "check": False}]), exe="Port/missing.exe")
        self.assertEqual(wl.plan_launch(g, {}).needs, ["your srally2.zip"])

    def test_versions_do_not_inherit_the_main_entrys_files(self):
        cfg = wl.load_config(wl.CONFIG_PATH if hasattr(wl, "CONFIG_PATH") else Path("launcher.json"))
        g = next(g for g in cfg.games if g.id == "dirtdash")
        by_id = {vid: e.roms for vid, _, e in wl.game_versions(g, cfg.emulators)}
        self.assertTrue(by_id["main"])
        self.assertFalse(by_id["mame"])

class StockMameTests(unittest.TestCase):
    """Ordinary MAME refuses the FFB build's options, so the games that use that build have a plain version too."""

    def test_every_ffb_build_game_has_one_without_its_options(self):
        root = Path(tempfile.mkdtemp())
        cfg = wl.load_config(wl.CONFIG_PATH)
        (root / "Emulators" / "MAME-full").mkdir(parents=True)
        (root / "Emulators" / "MAME-full" / "mame.exe").write_bytes(b"")
        (root / "ROMs" / "mame").mkdir(parents=True)
        seen = 0
        with mock.patch.object(wl, "APP_DIR", root):
            for g in cfg.games:
                vs = {vid: e for vid, _, e in wl.game_versions(g, cfg.emulators)}
                ffb = [e for e in vs.values() if e.emulator == "mame-ffb"]
                if not ffb:
                    continue
                seen += 1
                stock = vs["mame-stock"]
                self.assertEqual(stock.rom, ffb[0].rom, g.id)
                (root / "ROMs" / "mame" / f"{stock.rom}.zip").write_bytes(b"")
                plan = wl.plan_launch(stock, cfg.emulators)
                self.assertTrue(plan.ready, g.id)
                self.assertNotIn("ffb", " ".join(plan.cmd))
        self.assertEqual(seen, 10)


class FakeProc:
    def __init__(self):
        self.pid, self.code = 4242, None

    def poll(self):
        return self.code


class CaptureStopTests(unittest.TestCase):
    """Capture title screens with a pretend game: it can always be stopped, and nothing waits on the game."""

    @classmethod
    def setUpClass(cls):
        wl.pygame.init()

    def setUp(self):
        self.app = wl.App(headless=True)
        self.app.headless = False  # as on the real screen, but no window is touched
        self.app.set_window_visible = lambda v: None
        self.games = self.app.config.games[:2]
        for g in self.games:  # as if installed
            self.app.plans[g.id] = mock.Mock(ready=True)
        self.esc, self.killed, self.procs, self.shot = False, [], [], None
        self.grab_waits = None
        test = self

        def popen(cmd, cwd=None):
            p = FakeProc()
            test.procs.append(p)
            return p

        def grab(pid):
            if test.grab_waits:
                test.grab_waits.wait(5)
            return test.shot

        def kill(pid):
            test.killed.append(pid)
            for p in test.procs:
                p.code = 1

        patches = [mock.patch.object(wl.artwork, "key_down", lambda vk: test.esc),
                   mock.patch.object(wl.artwork, "kill_tree_async", kill),
                   mock.patch.object(wl.artwork, "capture_process", grab),
                   mock.patch.object(wl.subprocess, "Popen", popen),
                   mock.patch.object(wl, "prepare_launch", lambda plan: None),
                   mock.patch.object(wl.os, "name", "nt")]
        for pt in patches:
            pt.start()
            self.addCleanup(pt.stop)
        self.app.config.settings["capture_seconds"] = 5
        self.app.start_capture(self.games)
        self.assertEqual(self.app.state, "capture")

    def run_for(self, seconds, actions=()):
        for _ in range(int(seconds * 10)):
            if self.app.state != "capture":
                return
            self.app.update_capture(0.1, list(actions))

    def test_esc_stops_while_a_game_is_in_front(self):
        self.run_for(4)  # the gap, then the first game starts
        self.assertEqual(len(self.procs), 1)
        self.esc = True
        self.run_for(1)
        self.assertEqual(self.killed, [4242])
        self.assertEqual(self.app.state, "browse")
        self.assertEqual(len(self.procs), 1)  # the second game never started

    def test_esc_held_from_before_does_not_stop_it(self):
        self.esc = True
        self.app.capture["esc"] = True
        self.run_for(4)
        self.assertEqual(self.app.state, "capture")

    def test_the_menu_button_stops_it_between_games(self):
        self.run_for(1, ["back"])
        self.assertEqual((self.app.state, self.procs), ("browse", []))

    def test_a_window_that_does_not_answer_is_closed_and_the_run_goes_on(self):
        import threading as th
        self.grab_waits = th.Event()  # the grab hangs
        self.run_for(3 + 5 + 1)
        self.assertEqual(self.app.capture["phase"], "grab")
        self.run_for(wl.App.CAPTURE_GRAB_LIMIT + 1)
        self.assertEqual(self.killed, [4242])  # closed, and the launcher kept going meanwhile
        self.run_for(4)
        self.assertEqual(len(self.procs), 2)  # on to the next game
        self.grab_waits.set()

    def test_a_picture_is_saved(self):
        self.shot = (64, 64, bytes([200]) * (64 * 64 * 4))
        saved = []
        self.app.save_capture = lambda g, shot: saved.append(g.id)
        self.run_for(30)
        self.assertEqual(saved, [g.id for g in self.games])
        self.assertEqual(self.app.state, "browse")

class FakeSDL:
    """Stands in for SDL2's haptic calls; records what the launcher asked of the wheel."""
    def __init__(self, names=(b"Wheel",), caps=1 << 7):
        self.names, self.caps, self.calls, self.coeff = list(names), caps, [], None

    def SDL_InitSubSystem(self, f): return 0
    def SDL_NumHaptics(self): return len(self.names)
    def SDL_HapticName(self, i): return self.names[i]
    def SDL_HapticOpen(self, i): self.calls.append(("open", i)); return 1000 + i
    def SDL_HapticQuery(self, h): return self.caps
    def SDL_HapticNewEffect(self, h, e): return 0
    def SDL_HapticUpdateEffect(self, h, eid, e):
        self.coeff = e._obj.condition.right_coeff[0]; self.calls.append(("update", self.coeff))
    def SDL_HapticRunEffect(self, h, eid, n): self.calls.append(("run",))
    def SDL_HapticStopAll(self, h): self.calls.append(("stop",))
    def SDL_HapticClose(self, h): self.calls.append(("close",))


def fake_exe(path: Path, bits: int = 64) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    head = b"MZ" + bytes(58) + (64).to_bytes(4, "little") + b"PE\0\0"
    path.write_bytes(head + (0x8664 if bits == 64 else 0x14C).to_bytes(2, "little") + b"rest")
    return path


def fake_crt(folder: Path) -> Path:
    (folder / "Shaders").mkdir(parents=True)
    (folder / "ReShade64.dll").write_bytes(b"MZ 64-bit ReShade")
    (folder / "ReShade32.dll").write_bytes(b"MZ 32-bit ReShade")
    for name in (crt.SHADER, "ReShade.fxh"):
        (folder / "Shaders" / name).write_text("effect", encoding="utf-8")
    return folder


class CrtTests(unittest.TestCase):
    SPEC = {"lines": 384, "columns": 496, "dll": "opengl32"}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.crt = fake_crt(self.dir / "CRT")
        self.exe = fake_exe(self.dir / "Game" / "game.exe")

    def test_goes_in_for_the_game_and_comes_out_after(self):
        env = crt.put_in(self.crt, "daytona", self.exe, self.SPEC, 2560, 1440)
        dll = self.exe.parent / "opengl32.dll"
        self.assertEqual(dll.read_bytes(), b"MZ 64-bit ReShade")
        self.assertEqual(env["RESHADE_DISABLE_INPUT_HOOK"], "1")  # the wheel and its force feedback stay the game's
        self.assertTrue((Path(env["RESHADE_BASE_PATH_OVERRIDE"]) / "ReShade.ini").is_file())
        self.assertTrue(crt.take_out(self.crt))
        self.assertEqual(sorted(p.name for p in self.exe.parent.iterdir()), ["game.exe"])
        self.assertFalse((self.crt / "in-use.txt").exists())

    def test_a_games_own_dll_is_never_touched(self):
        own = self.exe.parent / "opengl32.dll"
        own.write_bytes(b"MZ the game's own")
        with self.assertRaises(crt.CrtError):
            crt.put_in(self.crt, "x", self.exe, self.SPEC, 2560, 1440)
        crt.take_out(self.crt)
        self.assertEqual(own.read_bytes(), b"MZ the game's own")
        own.unlink()
        crt.put_in(self.crt, "x", self.exe, self.SPEC, 2560, 1440)
        own.write_bytes(b"MZ put there meanwhile")  # ours was replaced by something else while the game ran
        self.assertTrue(crt.take_out(self.crt))
        self.assertEqual(own.read_bytes(), b"MZ put there meanwhile")

    def test_one_still_in_use_is_taken_out_later(self):
        crt.put_in(self.crt, "x", self.exe, self.SPEC, 2560, 1440)
        with mock.patch.object(Path, "unlink", side_effect=PermissionError):
            self.assertFalse(crt.take_out(self.crt))
        self.assertTrue((self.exe.parent / "opengl32.dll").exists())
        self.assertTrue(crt.take_out(self.crt))
        self.assertFalse((self.exe.parent / "opengl32.dll").exists())

    def test_32bit_games_and_starters_of_64bit_ones(self):
        exe = fake_exe(self.dir / "Old" / "old.exe", bits=32)
        crt.put_in(self.crt, "old", exe, {**self.SPEC, "dll": "d3d9"}, 1920, 1080)
        self.assertEqual((exe.parent / "d3d9.dll").read_bytes(), b"MZ 32-bit ReShade")
        crt.take_out(self.crt)
        crt.put_in(self.crt, "old", exe, {**self.SPEC, "dll": "dxgi", "bits": 64}, 1920, 1080)
        self.assertEqual((exe.parent / "dxgi.dll").read_bytes(), b"MZ 64-bit ReShade")

    def test_vulkan_needs_nothing_beside_the_game(self):
        env = crt.put_in(self.crt, "rush", self.exe, {**self.SPEC, "dll": "vulkan"}, 2560, 1440)
        self.assertIn(crt.LAYER, env["VK_INSTANCE_LAYERS"])
        layer = json.loads((Path(env["VK_ADD_LAYER_PATH"]) / "ReShade.json").read_text(encoding="utf-8"))
        self.assertEqual(Path(layer["layer"]["library_path"]), self.crt / "ReShade64.dll")
        self.assertEqual([p.name for p in self.exe.parent.iterdir()], ["game.exe"])

    def test_scanlines_follow_the_original_monitor_and_the_screen(self):
        def lines(spec, h): return crt.shape(spec, h * 16 // 9, h)["scanline_thickness"]
        self.assertEqual([lines({"lines": n}, 1440) for n in (216, 384, 480)], [7, 4, 3])
        self.assertEqual([lines({"lines": n}, 2160) for n in (216, 384, 480)], [10, 6, 4])
        self.assertEqual(lines({"lines": 480}, 720), 2)  # one pixel per line would show no lines at all
        for h in (720, 1080, 1440, 2160, 4320):  # other widths tint the picture
            self.assertEqual(crt.shape(self.SPEC, 0, h)["mask_triad_width"] % 3, 0)

    def test_installing_takes_only_what_it_needs(self):
        new = self.dir / "New"

        def fetch(url, out, sha256=None):
            if "reshade.me" in url:
                self.assertTrue(sha256)
                with zipfile.ZipFile(out, "w") as z:
                    for n in ("ReShade64.dll", "ReShade32.dll", "other.txt"):
                        z.writestr(n, b"MZ" if n.endswith("dll") else b"x")
            elif "crt-royale" in url:
                with zipfile.ZipFile(out, "w") as z:
                    z.writestr("r-1/reshade-shaders/Shaders/crt-royale.fx", "fx")
                    z.writestr("r-1/reshade-shaders/Shaders/../../../evil.txt", "no")
                    z.writestr("r-1/README.md", "no")
            else:
                out.write_text("header", encoding="utf-8")
            return out

        crt.install(new, fetch=fetch)
        self.assertTrue(crt.installed(new))
        self.assertEqual(sorted(p.name for p in new.rglob("*") if p.is_file()),
                         ["ReShade.fxh", "ReShade32.dll", "ReShade64.dll", "crt-royale.fx"])
        self.assertFalse(list(self.dir.rglob("evil.txt")))


class CrtMenuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        wl.pygame.init()
        cls.app = wl.App(headless=True)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        p = mock.patch.object(wl, "CRT_DIR", self.dir / "CRT")
        p.start()
        self.addCleanup(p.stop)
        self.app.crt_on, self.app.crt_games, self.app.builds, self.app.state = False, {}, {}, "browse"

    def select(self, gid):
        self.app.tab = 0
        self.app.sel[0] = [g.id for g in self.app.tab_games()].index(gid)
        return self.app.current_game()

    def labels(self):
        return [label for label, _ in self.app.menu_items()]

    def press(self, start):
        next(fn for label, fn in self.app.menu_items() if label.startswith(start))()

    def test_offered_only_where_it_belongs(self):
        self.select("daytona")
        self.assertTrue(any(x.startswith("Install the CRT filter") for x in self.labels()))
        self.assertFalse(any(x.startswith("CRT filter") for x in self.labels()))
        fake_crt(wl.CRT_DIR)
        self.assertIn("CRT filter: off", self.labels())
        self.select("wmmt6rr")  # made for a flat panel
        self.assertNotIn("CRT filter: off", self.labels())

    def test_one_switch_for_all_and_one_per_game(self):
        app = self.app
        fake_crt(wl.CRT_DIR)
        daytona = self.select("daytona")
        self.assertFalse(app.crt_of(daytona))
        self.press("CRT filter:")
        self.assertTrue(app.crt_of(daytona))
        taxi = self.select("crzytaxi")
        self.assertFalse(app.crt_of(taxi))
        self.press("CRT filter for all")
        self.assertTrue(app.crt_of(taxi))
        self.press("CRT filter:")
        self.assertFalse(app.crt_of(taxi))
        self.assertTrue(app.crt_of(daytona))
        self.assertFalse(app.crt_of(next(g for g in app.config.games if g.id == "wmmt6rr")))

    def test_every_version_says_for_itself_how_the_filter_gets_in(self):
        emus = self.app.config.emulators
        dirt = next(g for g in self.app.config.games if g.id == "dirtdash")  # a port, with MAME as another version
        specs = {v: wl.crt_spec(dirt, g, emus) for v, _, g in wl.game_versions(dirt, emus)}
        self.assertNotIn("args", specs["main"])
        self.assertEqual(specs["mame"]["args"], ["-video", "opengl"])
        sega = next(g for g in self.app.config.games if g.id == "srallyc")
        specs = {v: wl.crt_spec(sega, g, emus) for v, _, g in wl.game_versions(sega, emus)}
        self.assertEqual(specs["wanszai"]["dll"], "dxgi")
        self.assertIsNone(specs["remodel"])

    def test_the_game_starts_even_when_the_filter_cannot(self):
        app = self.app
        fake_crt(wl.CRT_DIR)
        g = self.select("daytona")
        app.crt_on = True
        exe = fake_exe(self.dir / "SM" / "supermodel.exe")
        plan = wl.LaunchPlan([str(exe), "x.zip"], exe.parent, None, None)
        with mock.patch.object(crt, "screen_size", return_value=(2560, 1440)), mock.patch.object(wl, "log"):
            extra, env = app.crt_start(g, app.effective(g), plan)
            self.assertEqual(extra, ["-res=2560,1440"])
            self.assertIn("PATH", {k.upper() for k in env})
            crt.take_out(wl.CRT_DIR)
            (exe.parent / "opengl32.dll").write_bytes(b"MZ its own")
            self.assertEqual(app.crt_start(g, app.effective(g), plan), ([], None))


class SpringTests(unittest.TestCase):
    def test_holds_and_lets_go(self):
        sdl = FakeSDL()
        sp = spring_mod.Spring(sdl=sdl)
        sp.set(0.5)
        sp.set(0.5)  # nothing new to tell the wheel
        sp.set(1.0)
        sp.set(0)
        self.assertEqual(sdl.calls, [("open", 0), ("update", 16384), ("run",), ("update", 32767), ("stop",), ("close",)])

    def test_picks_the_named_wheel_and_gives_up_quietly(self):
        sdl = FakeSDL(names=(b"Xbox pad", b"Logitech G29"))
        spring_mod.Spring("g29", sdl=sdl).set(0.4)
        self.assertEqual(sdl.calls[0], ("open", 1))
        sdl = FakeSDL(caps=0)  # a pad that only rumbles
        sp = spring_mod.Spring(sdl=sdl)
        sp.set(0.4)
        sp.set(0.6)
        self.assertTrue(sp.failed)
        self.assertEqual([c[0] for c in sdl.calls], ["open", "close"])  # tried once, not every frame

    def test_the_effect_is_laid_out_like_sdls(self):
        import ctypes
        self.assertEqual(ctypes.sizeof(spring_mod._Condition), 68)
        self.assertEqual(spring_mod._Condition.length.offset, 20)
        self.assertEqual(spring_mod._Condition.right_coeff.offset, 42)

    def test_mame_spring_args(self):
        self.assertEqual(wl.mame_spring_args(48), ["-ffb_gain", "80", "-ffb_spring", "0"])  # as before
        self.assertEqual(wl.mame_spring_args(30), ["-ffb_gain", "50", "-ffb_spring", "0"])
        self.assertEqual(wl.mame_spring_args(0), ["-ffb_gain", "0", "-ffb_spring", "0"])
        self.assertEqual(wl.mame_spring_args(80), ["-ffb_gain", "100", "-ffb_spring", "80"])


class SpringMenuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        wl.pygame.init()
        cls.app = wl.App(headless=True)

    def setUp(self):
        self.sdl = FakeSDL()
        self.app.spring = spring_mod.Spring(sdl=self.sdl)
        self.app.springs, self.app.builds, self.app.state, self.app.springs_on = {}, {}, "browse", True

    def select(self, game_id):
        app = self.app
        app.tab = 0
        app.sel[0] = [g.id for g in app.tab_games()].index(game_id)
        return app.current_game()

    def spring_row(self):
        return [i for i, (label, _) in enumerate(self.app.menu_items()) if label.startswith("Centring spring:")]

    def test_each_game_keeps_its_own(self):
        app = self.app
        taxi = self.select("crzytaxi")
        start = app.spring_of(taxi)
        self.assertTrue(self.spring_row())
        app.menu_items()[self.spring_row()[0]][1]()
        self.assertEqual(app.spring_of(taxi), start + 10)
        self.assertEqual(app.spring_of(self.select("slipstrm")), app.effective(self.select("slipstrm")).spring)
        app.springs["crzytaxi"] = 100
        app.step_spring(taxi)
        self.assertEqual(app.springs["crzytaxi"], 0)  # wraps round to off

    def test_only_where_there_is_no_force_feedback(self):
        app = self.app
        self.select("scud")
        self.assertEqual(self.spring_row(), [])
        g = self.select("ridgerac")
        self.assertEqual(app.spring_of(g), 48)  # the FFB MAME build's spring, as it was
        self.assertTrue(self.spring_row())
        app.builds["ridgerac"] = "rrc"  # the port has its own force feedback
        self.assertEqual(self.spring_row(), [])

    def test_one_switch_turns_them_all_off(self):
        app = self.app
        g = self.select("crzytaxi")
        self.assertIn("Centring springs: on, set per game", [l for l, _ in app.menu_items()])
        next(f for l, f in app.menu_items() if l.startswith("Centring springs"))()
        self.assertFalse(app.springs_on)
        self.assertEqual(self.spring_row(), [])  # nothing to set per game while they're off
        started = []
        plan = types.SimpleNamespace(ready=True, cmd=["game.exe"], cwd=Path("."), url=None, problem=None)
        with mock.patch.object(wl, "plan_launch", return_value=plan), \
                mock.patch.object(wl, "prepare_launch", return_value=[]), \
                mock.patch.object(wl.subprocess, "Popen", side_effect=lambda cmd, cwd=None, env=None: started.append(cmd)):
            app.launch(g)
            app.update(20)
            app.game_ended(killed=False)
            app.launch(self.select("ridgerac"))
            app.game_ended(killed=False)
        self.assertEqual(self.sdl.calls, [])  # the launcher never touched the wheel
        self.assertEqual(started[1][-4:], ["-ffb_gain", "0", "-ffb_spring", "0"])  # nor does MAME add one

    def test_felt_while_choosing_and_while_playing(self):
        app = self.app
        g = self.select("crzytaxi")
        app.springs["crzytaxi"] = 30
        app.state, app.menu_index = "menu", self.spring_row()[0]
        app.update(0)
        self.assertEqual(self.sdl.coeff, round(0.3 * 32767))
        app.menu_index = 0
        app.update(0)
        self.assertEqual(self.sdl.calls[-1], ("close",))  # off the row: the wheel is let go

        started = []
        plan = types.SimpleNamespace(ready=True, cmd=["game.exe"], cwd=Path("."), url=None, problem=None)
        with mock.patch.object(wl, "plan_launch", return_value=plan), \
                mock.patch.object(wl, "prepare_launch", return_value=[]), \
                mock.patch.object(wl.subprocess, "Popen", side_effect=lambda cmd, cwd=None, env=None: started.append(cmd)):
            app.state = "browse"
            app.launch(g)
            app.update(1)
            self.assertNotEqual(self.sdl.calls[-1][0], "run")  # the game gets the wheel first
            app.update(10)
            self.assertEqual(self.sdl.coeff, round(0.3 * 32767))
            app.game_ended(killed=False)
            self.assertEqual(self.sdl.calls[-1], ("close",))
            app.springs["ridgerac"] = 30
            app.launch(self.select("ridgerac"))
            app.update(0)
            self.assertEqual(self.sdl.calls[-1], ("close",))  # MAME makes this one itself
            app.game_ended(killed=False)
        self.assertEqual(started, [["game.exe"], ["game.exe", "-ffb_gain", "50", "-ffb_spring", "0"]])

class ArtworkTests(unittest.TestCase):
    def setUp(self):
        self.art = Path(tempfile.mkdtemp())

    def test_your_own_picture_then_captured_then_libretro(self):
        self.assertIsNone(artwork.find_art(self.art, "scud"))
        (self.art / "libretro").mkdir()
        (self.art / "libretro" / "scud.png").write_bytes(b"x")
        self.assertEqual(artwork.find_art(self.art, "scud").parent.name, "libretro")
        (self.art / "captured").mkdir()
        (self.art / "captured" / "scud.png").write_bytes(b"x")
        self.assertEqual(artwork.find_art(self.art, "scud").parent.name, "captured")
        (self.art / "scud.jpg").write_bytes(b"x")
        self.assertEqual(artwork.find_art(self.art, "scud"), self.art / "scud.jpg")
        # the Menu's Pictures choice
        self.assertIsNone(artwork.find_art(self.art, "scud", "titles"))
        self.assertEqual(artwork.find_art(self.art, "scud", "downloaded").parent.name, "libretro")
        self.assertEqual(artwork.find_art(self.art, "scud", "captured").parent.name, "captured")
        self.assertIsNone(artwork.find_art(self.art, "daytona", "captured"))  # none of that kind: its title card

    def test_libretro_tries_titles_then_snaps_then_flyers(self):
        asked = []

        def fetch(url):
            asked.append(url)
            return artwork.PNG + b"snap" if "Named_Snaps" in url else None

        out = artwork.download_libretro(self.art, "cruisn", ["MAME/Cruis'n USA (rev L4.1)"], fetch)
        self.assertEqual(out.read_bytes(), artwork.PNG + b"snap")
        self.assertEqual(asked[0], "https://raw.githubusercontent.com/libretro-thumbnails/MAME/master/Named_Titles/"
                                   "Cruis%27n%20USA%20%28rev%20L4.1%29.png")
        self.assertEqual(len(asked), 2)
        self.assertIsNone(artwork.download_libretro(self.art, "x", ["MAME/Nothing"], lambda url: None))

    def test_black_screens_are_not_kept(self):
        self.assertTrue(artwork.mostly_black(bytes(4 * 640 * 480)))
        self.assertFalse(artwork.mostly_black(bytes([200, 120, 40, 255]) * (640 * 480)))


if __name__ == "__main__":
    sys.exit(unittest.main())
