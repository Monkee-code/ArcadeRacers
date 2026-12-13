"""Wheel Launcher: one fullscreen menu for arcade racing games, driven by a steering wheel.

Games, emulators and paths live in launcher.json. The wheel's buttons are learned once
(first start, or Menu > Set up wheel) and kept in bindings.json.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from dataclasses import dataclass, field, fields, replace
from pathlib import Path, PureWindowsPath
from xml.sax.saxutils import escape as xml_escape, unescape as xml_unescape

# Keep reading the wheel while an emulator has the focus, for the quit combo.
os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame  # noqa: E402

import artwork  # noqa: E402
import crt  # noqa: E402
import mods  # noqa: E402
import spring as spring_mod  # noqa: E402
import updater  # noqa: E402

# The launcher's folder: next to the exe when it's packaged (PyInstaller), else next to this file. Every
# relative path in launcher.json starts here, so the whole folder can move to another drive or PC.
APP_DIR = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
CONFIG_PATH = APP_DIR / "launcher.json"
BINDINGS_PATH = APP_DIR / "bindings.json"
ART_DIR = APP_DIR / "art"
CRT_DIR = APP_DIR / "CRT"  # the CRT filter and its settings (see crt.py)
LOG_PATH = APP_DIR / "launcher.log"
STATE_PATH = APP_DIR / "state.json"  # view, last tab and game
UPDATES_PATH = APP_DIR / "updates.json"  # the release each updated folder is on
# Files packed into the exe (PyInstaller's _MEIPASS), else beside this file: the window's icon
RES_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
ICON_PATH = RES_DIR / "icon" / "ArcadeRacers-icon-1024-night.png"

W, H = 1280, 720
COLS, ROWS_VISIBLE = 5, 3
TILE_W, TILE_H = 220, 124
GAP_X, GAP_Y = 18, 18
GRID_LEFT = (W - (COLS * TILE_W + (COLS - 1) * GAP_X)) // 2
GRID_TOP = 96
ROW_STEP = TILE_H + GAP_Y
CARD_W, CARD_H = 460, 270  # the carousel's centre card
VIEWS = ("grid", "carousel")

BG = (11, 13, 19)
TEXT = (236, 238, 244)
DIM = (150, 156, 172)
FAINT = (92, 98, 114)
GREEN = (80, 205, 125)
AMBER = (236, 172, 64)
RED = (236, 92, 84)
BLUE = (96, 170, 236)
MULTI_COLORS = {"online": (44, 120, 210), "local": (150, 84, 200)}

FFB_LABELS = {
    "native": ("Native FFB in the emulator (its drive board is emulated)", GREEN),
    "native-dev": ("Native FFB in Supermodel (needs a recent dev build)", GREEN),
    "plugin": ("Needs FFB Arcade Plugin", AMBER),
    "mame-ffb": ("Native FFB in the MAME build with -output ffb", GREEN),
    "spring": ("Centring spring only (no motor signal in MAME)", AMBER),
    "loader": ("FFB through TeknoParrot", BLUE),
    "port": ("FFB built into the port", GREEN),
    "enhanced": ("Drive board + ENHANCED FFB", GREEN),
    "none": ("No force feedback yet (see note)", RED),
    "port-wip": ("Port: force feedback in progress", AMBER),
    "vibration": ("The game's own shake only, no steering force", AMBER),
}

# ---------------------------------------------------------------------------
# Config and launching


@dataclass
class Game:
    id: str
    title: str
    system: str
    year: int | None = None
    emulator: str | None = None
    rom: str | None = None
    exe: str | None = None
    args: list | None = None
    extra_args: list | None = None  # added after the emulator's args
    cwd: str | None = None
    ffb: str | None = None
    note: str = ""
    url: str | None = None
    builds: dict | None = None  # emulator id -> what changes when the game runs on that build (extra_args, ffb, note)
    versions: list | None = None  # other ways to play it: [{"id", "label", "exe" or "emulator", ...}]
    version_label: str | None = None  # this entry's own way, in the Menu's Version choice
    source: str | None = None  # the "updates" entry that installs and updates it
    libretro: list | None = None  # "<repository>/<file name>" in libretro-thumbnails, for its card picture
    capture_after: float | None = None  # seconds from start to its title screen, for Capture title screens
    default: str | None = None  # the version used until you pick one (an id from versions); the entry itself if unset
    spring: int | None = None  # centring spring in percent, where the game has no force feedback (Menu changes it)
    multiplayer: dict | None = None  # {"online": "how", "local": "how"}: what this version offers, as its project says
    # The files a port needs, as its project lists them: [{"file": "roms/x.zip", "what": "...", "optional": true}];
    # paths from the exe's folder, "a|b" when either will do; "check": false for ones its own setup asks for
    roms: list | None = None
    # Its tube monitor, for the CRT filter: {"lines": 384, "columns": 496}; a port adds how the filter gets in: "dll"
    # (see crt.py), and "args" to start it with, where {width} and {height} are the screen's
    crt: dict | None = None

    @classmethod
    def from_dict(cls, d: dict) -> "Game":
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in d.items() if k in known})


@dataclass
class LaunchPlan:
    cmd: list | None
    cwd: Path | None
    problem: str | None
    url: str | None
    fixups: list = field(default_factory=list)  # (kind, file, games folder) to update before starting
    missing: list = field(default_factory=list)  # [(file name, what it is)] the game needs and doesn't have
    folder: str = ""  # where those go
    optional: list = field(default_factory=list)  # [(file name, what it adds)] it could use and doesn't have
    needs: list = field(default_factory=list)  # [what] for files the port's own setup asks for

    @property
    def ready(self) -> bool:
        return self.cmd is not None and self.problem is None


@dataclass
class Config:
    settings: dict
    systems: list
    emulators: dict
    games: list
    updates: list = field(default_factory=list)


def load_config(path: Path = CONFIG_PATH) -> Config:
    data = json.loads(path.read_text(encoding="utf-8"))
    games = [Game.from_dict(g) for g in data.get("games", [])]
    known_systems = {s["id"] for s in data.get("systems", [])}
    systems = list(data.get("systems", []))
    for g in games:  # a game with an unlisted system still gets a tab
        if g.system not in known_systems:
            systems.append({"id": g.system, "name": g.system, "color": "#777777"})
            known_systems.add(g.system)
    return Config(data.get("settings", {}), systems, data.get("emulators", {}), games, data.get("updates", []))


def log(msg: str) -> None:
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


def resolve_path(p, base: Path) -> Path:
    q = Path(os.path.expandvars(os.path.expanduser(str(p))))
    return Path(os.path.normpath(q if q.is_absolute() else base / q))


# ---------------------------------------------------------------------------
# TeknoParrot keeps absolute paths (each profile's GamePath, its ROM scan folders). Before a TeknoParrot game
# starts, paths that no longer exist are pointed back into the games folder, so the folder stays portable.

WIN_ABS = re.compile(r"^[A-Za-z]:[\\/]")


def relocate(path: str, games_dir: Path) -> str | None:
    """A path under some old games folder, found again under games_dir; None if it can't be."""
    parts = PureWindowsPath(path).parts
    for i in range(1, len(parts)):
        if (games_dir / parts[i]).exists():
            candidate = games_dir.joinpath(*parts[i:])
            if candidate.exists():
                return str(candidate)
    return None


def _read_xml_text(path: Path) -> tuple[str, bool]:
    raw = path.read_bytes()
    bom = raw.startswith(b"\xef\xbb\xbf")
    return raw.decode("utf-8-sig"), bom


def _write_xml_text(path: Path, text: str, bom: bool) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes((b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8"))
    os.replace(tmp, path)


def fix_profile_paths(profile: Path, games_dir: Path) -> list[str]:
    """Point the profile's missing absolute paths into games_dir. Returns what changed."""
    if not profile.is_file() or not games_dir.is_dir():
        return []
    text, bom = _read_xml_text(profile)
    changes = []
    for value in set(re.findall(r">([^<>]+)<", text)):
        old = xml_unescape(value)
        if WIN_ABS.match(old) and not Path(old).exists():
            new = relocate(old, games_dir)
            if new:
                text = text.replace(f">{value}<", f">{xml_escape(new)}<")
                changes.append(f"{old} -> {new}")
    if changes:
        _write_xml_text(profile, text, bom)
    return changes


def fix_scan_dirs(settings: Path, games_dir: Path) -> list[str]:
    """TeknoParrot's ROM scan folders: drop missing ones and make sure games_dir is listed."""
    if not settings.is_file() or not games_dir.is_dir():
        return []
    text, bom = _read_xml_text(settings)
    m = re.search(r"<RomScanDirectories\s*/>|<RomScanDirectories>(.*?)</RomScanDirectories>", text, re.S)
    if not m:
        return []
    dirs = [xml_unescape(d) for d in re.findall(r"<string>(.*?)</string>", m.group(1) or "")]
    keep = [d for d in dirs if Path(d).is_dir()]
    if not any(Path(d).resolve() == games_dir.resolve() for d in keep):
        keep.append(str(games_dir))
    if keep == dirs:
        return []
    block = "<RomScanDirectories>" + "".join(f"<string>{xml_escape(d)}</string>" for d in keep) + "</RomScanDirectories>"
    _write_xml_text(settings, text[:m.start()] + block + text[m.end():], bom)
    return [f"scan folders: {dirs} -> {keep}"]


def prepare_launch(plan: LaunchPlan) -> list[str]:
    changes = []
    for kind, path, games_dir in plan.fixups:
        changes += fix_profile_paths(path, games_dir) if kind == "profile" else fix_scan_dirs(path, games_dir)
    return changes


def build_options(game: Game, emulators: dict) -> list:
    """The emulators a game can run on: its own, then its emulator's 'alternatives'."""
    if not game.emulator:
        return []
    alts = emulators.get(game.emulator, {}).get("alternatives", [])
    return [game.emulator] + [a for a in alts if a in emulators and a != game.emulator]


def with_build(game: Game, emu_id: str | None) -> Game:
    """The game as it runs on another build: that emulator, plus the game's 'builds' entry for it."""
    if not emu_id or emu_id == game.emulator:
        return game
    known = {f.name for f in fields(Game)} - {"id", "title", "system", "builds"}
    over = {k: v for k, v in (game.builds or {}).get(emu_id, {}).items() if k in known}
    return replace(game, emulator=emu_id, **over)


MAIN = "main"
_PORT_RESETS = dict(emulator=None, rom=None, args=None, extra_args=None, cwd=None, note="", url=None, source=None,
                    ffb=None, builds=None, roms=None)

MAME_SPRING = 0.6  # the FFB MAME build's spring for a game it has no motor signal for, before -ffb_gain
SPRING_STEP = 10


def spring_kind(g: Game) -> str | None:
    """Who makes the centring spring: the launcher (no force feedback at all), MAME (its spring-only games), or nobody."""
    if g.ffb in ("none", "vibration"):
        return "launcher"
    if g.ffb == "spring" and g.emulator == "mame-ffb":
        return "mame"
    return None


def mame_spring_args(percent: int) -> list:
    """The FFB MAME build's spring is max(-ffb_spring, 60%) x -ffb_gain: below 60% lower the gain, above it raise the spring."""
    t = max(0, min(percent, 100)) / 100.0
    if t <= MAME_SPRING:
        return ["-ffb_gain", str(round(t / MAME_SPRING * 100)), "-ffb_spring", "0"]
    return ["-ffb_gain", "100", "-ffb_spring", str(round(t * 100))]


_TPO: dict = {}


def multiplayer_of(g: Game, emulators: dict) -> dict:
    """What g (as it runs) offers: its own "multiplayer", or for a TeknoParrot game, TeknoParrot Online when the
    game's TeknoParrot profile says it has it (HasTpoSupport), so new TeknoParrot games need no entry."""
    if g.multiplayer:
        return {k: v for k, v in g.multiplayer.items() if k in ("online", "local") and v}
    if g.emulator != "teknoparrot":
        return {}
    prof = g.rom or next((a.split("=", 1)[1] for a in (g.args or []) if str(a).startswith("--profile=")), None)
    exe = emulators.get("teknoparrot", {}).get("exe")
    if not prof or not exe:
        return {}
    path = resolve_path(exe, APP_DIR).parent / "GameProfiles" / prof
    if path not in _TPO:
        try:
            _TPO[path] = bool(re.search(r"<HasTpoSupport>\s*true\s*</HasTpoSupport>",
                                        path.read_text(encoding="utf-8", errors="replace"), re.I))
        except OSError:
            _TPO[path] = False
    return {"online": "TeknoParrot Online"} if _TPO[path] else {}


def multiplayer_tags(mp: dict) -> list:
    return [t for t in ("online", "local") if mp.get(t)]


def game_versions(game: Game, emulators: dict) -> list:
    """[(id, label, game as that version runs)]: the entry itself, its emulator's alternatives, its 'versions'."""
    if game.version_label:
        label = game.version_label
    elif game.emulator:
        e = emulators.get(game.emulator, {})
        label = e.get("short", e.get("name", game.emulator))
    else:
        label = "PC port"
    out = [(MAIN, label, game)]
    for alt in build_options(game, emulators)[1:]:
        out.append((alt, emulators[alt].get("short", alt), with_build(game, alt)))
    known = {f.name for f in fields(Game)} - {"id", "title", "system", "versions"}
    for v in game.versions or []:
        base = replace(game, versions=None, multiplayer=None, roms=None, crt=None)  # each version says its own
        if "exe" in v and "emulator" not in v:  # a port: nothing of the emulator's carries over
            base = replace(base, **_PORT_RESETS)
        over = {k: val for k, val in v.items() if k in known}
        out.append((v["id"], v.get("label", v["id"]), replace(base, **over)))
    return out


def crt_spec(game: Game, running: Game, emulators: dict) -> dict | None:
    """What the CRT filter needs for game as it runs now: its monitor, and how the filter gets into that version.
    None for a game made for a flat panel, or a version the filter can't work in."""
    screen = {k: v for k, v in (game.crt or {}).items() if k in ("lines", "columns", "shader")}
    if not screen.get("lines"):
        return None
    emu = emulators.get(running.emulator, {}).get("crt") if running.emulator and not running.exe else None
    spec = {**screen, **(emu or {}), **(running.crt or {})}
    return spec if spec.get("dll") else None


def show_path(p: Path) -> str:
    """A folder as people should see it: from the launcher's folder when it's inside it."""
    try:
        return str(p.relative_to(APP_DIR)).replace("\\", "/")
    except ValueError:
        return str(p)


def check_roms(game: Game, exe_dir: Path) -> tuple:
    """(missing, folder, optional, needs) from game.roms: see Game.roms."""
    missing, optional, needs, folders = [], [], [], []
    for r in game.roms or []:
        what = r.get("what", "")
        if not r.get("file") or r.get("check") is False:
            needs.append(what)
            continue
        choices = [resolve_path(f, exe_dir) for f in str(r["file"]).split("|")]
        if any(c.is_file() for c in choices):
            continue
        name = " or ".join(c.name for c in choices)
        if r.get("optional"):
            optional.append((name, what))
        else:
            missing.append((name, what))
            folders.append(choices[0].parent)
    folder = show_path(folders[0]) if folders and all(f == folders[0] for f in folders) else ""
    return missing, folder, optional, needs


def missing_text(plan: LaunchPlan) -> str:
    names = ", ".join(n for n, _ in plan.missing)
    return f"Missing {names}" + (f": put {'it' if len(plan.missing) == 1 else 'them'} in {plan.folder}"
                                 if plan.folder else "")


def plan_launch(game: Game, emulators: dict) -> LaunchPlan:
    emu = None
    if game.emulator:
        emu = emulators.get(game.emulator)
        if emu is None:
            return LaunchPlan(None, None, f"Unknown emulator '{game.emulator}' in launcher.json", game.url)
    emu = emu or {}
    exe = game.exe if game.exe else emu.get("exe")
    if not exe:
        return LaunchPlan(None, None, "Not installed: set its 'exe' in launcher.json", game.url)
    exe_path = resolve_path(exe, APP_DIR)
    if (game.source == "super3dxplus" and exe_path.parent.name in
            ("Super3DXPlus-JP", "Super3DXPlus-Japan", "Super3DXPlus-Export") and not exe_path.is_file()):
        # Older builds used JP. Current builds use the region from build-info.json.
        for region in ("Japan", "JP", "Export"):
            candidate = exe_path.parent.with_name("Super3DXPlus-" + region) / exe_path.name
            if candidate.is_file():
                exe_path = candidate
                break
    label = emu.get("name", "Game")
    if not exe_path.is_file():
        plan = LaunchPlan(None, None, f"{label} not found: put it in {show_path(exe_path.parent)}"
                          + emu.get("missing_hint", ""), game.url)
        plan.needs = [r.get("what", r.get("file", "")) for r in game.roms or [] if not r.get("optional")]
        return plan
    exe_dir = exe_path.parent
    missing, folder, optional, needs = check_roms(game, exe_dir)
    if missing:
        plan = LaunchPlan(None, None, "", game.url, missing=missing, folder=folder, optional=optional, needs=needs)
        plan.problem = missing_text(plan)
        return plan
    # romdir may be one folder or a list; the game's ROM is looked for in each, in order.
    dirs = emu.get("romdir", "roms")
    romdirs = [resolve_path(d, exe_dir) for d in (dirs if isinstance(dirs, list) else [dirs])] or [exe_dir]
    rom = game.rom or ""
    ext = emu.get("rom_ext", ".zip")
    romdir = next((d for d in romdirs if rom and (d / (rom + ext)).is_file()), romdirs[0])
    rom_file = romdir / (rom + ext) if rom else romdir
    if emu.get("check_rom") and rom and not rom_file.is_file():
        where = romdirs[0] if len(romdirs) == 1 else "any of " + "; ".join(map(str, romdirs))
        plan = LaunchPlan(None, None, f"ROM not found: {rom + ext} in {where}", game.url,
                          missing=[(rom + ext, f"{game.title} ({label}'s ROM set)")], folder=show_path(romdirs[0]))
        plan.problem = missing_text(plan)
        return plan
    values = dict(rom=rom, rom_file=str(rom_file), romdir=str(romdir), romdirs=";".join(map(str, romdirs)),
                  exe_dir=str(exe_dir), launcher_dir=str(APP_DIR))
    try:
        required = emu.get("require_file")
        if required and rom and not resolve_path(required.format(**values), exe_dir).is_file():
            return LaunchPlan(None, None, emu.get("require_message", "Missing {rom}").format(**values), game.url)
        template = game.args if game.args is not None else emu.get("args", [])
        args = [str(a).format(**values) for a in [*template, *(game.extra_args or [])]]
    except (KeyError, IndexError, ValueError) as e:
        return LaunchPlan(None, None, f"Bad 'args' or 'require_file' in launcher.json: {e}", game.url)
    cwd = resolve_path(game.cwd or emu.get("cwd") or exe_dir, APP_DIR)
    fixups = []
    games_dir = emu.get("teknoparrot_games")
    if games_dir and rom:
        games_dir = resolve_path(games_dir, APP_DIR)
        fixups = [("profile", exe_dir / "UserProfiles" / rom, games_dir),
                  ("settings", exe_dir / "ParrotData.xml", games_dir)]
    return LaunchPlan([str(exe_path), *args], cwd, None, game.url, fixups, optional=optional, needs=needs)


def kill_tree(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                       capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        proc.terminate()


# ---------------------------------------------------------------------------
# Wheel input

ACTIONS = ("left", "right", "up", "down", "prev_tab", "next_tab", "select", "back")
REPEATING = {"left", "right", "up", "down", "prev_tab", "next_tab"}
AXIS_PRESS = 0.5
STEER_DEAD = 0.18


def _hat(x, y):
    return {"kind": "hat", "guid": "*", "index": 0, "value": [x, y]}


def _button(i):
    return {"kind": "button", "guid": "*", "index": i}


HAT_NAV = {"left": _hat(-1, 0), "right": _hat(1, 0), "up": _hat(0, 1), "down": _hat(0, -1)}
DEFAULT_STEER = {"kind": "steer", "guid": "*", "index": 0, "left_sign": -1, "center": "auto"}
# Buttons 5 and 6 are the paddle shifters on many wheels (Logitech G29/G920 among them).
DEFAULTS = {"left": [], "right": [], "up": [], "down": [], "prev_tab": [_button(4)], "next_tab": [_button(5)],
            "select": [_button(0)], "back": [_button(1)]}
DEFAULT_COMBO = [_button(0), _button(1)]


def effective_bindings(saved: dict) -> dict:
    b = {"steer": saved.get("steer") or DEFAULT_STEER}
    for a in ACTIONS:
        b[a] = list(saved.get(a) or DEFAULTS[a])
    for a, hat in HAT_NAV.items():  # the D-pad always navigates
        if hat not in b[a]:
            b[a].append(hat)
    b["exit_combo"] = saved.get("exit_combo") or DEFAULT_COMBO
    return b


def load_saved_bindings() -> dict:
    try:
        return json.loads(BINDINGS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


HAT_NAMES = {(0, 1): "D-pad ↑", (0, -1): "D-pad ↓", (-1, 0): "D-pad ←", (1, 0): "D-pad →"}


def describe(b: dict | None) -> str:
    if not b:
        return "-"
    k = b["kind"]
    if k == "button":
        return f"Button {b['index'] + 1}"
    if k == "hat":
        return HAT_NAMES.get(tuple(b["value"]), "D-pad")
    if k == "axis":
        return f"Axis {b['index'] + 1}{'+' if b['sign'] > 0 else '−'}"
    if k == "steer":
        return "Wheel"
    return "?"


class Pads:
    """The open joysticks (wheels, pedals, shifters, pads), and what each binding reads."""

    def __init__(self):
        self.by_iid: dict = {}
        self.rest: dict = {}  # iid -> axis values when the device was opened

    def open_all(self):
        for i in range(pygame.joystick.get_count()):
            self.add(i)

    def add(self, device_index: int):
        try:
            js = pygame.joystick.Joystick(device_index)
        except pygame.error:
            return
        iid = js.get_instance_id()
        if iid in self.by_iid:
            return
        self.by_iid[iid] = js
        self.rest[iid] = [js.get_axis(a) for a in range(js.get_numaxes())]

    def remove(self, iid):
        self.by_iid.pop(iid, None)
        self.rest.pop(iid, None)

    def close_all(self):
        for js in self.by_iid.values():
            try:
                js.quit()
            except pygame.error:
                pass
        self.by_iid.clear()
        self.rest.clear()

    def devices(self):
        return list(self.by_iid.values())

    def matching(self, b: dict):
        guid = b.get("guid", "*")
        return [js for js in self.by_iid.values() if guid == "*" or js.get_guid() == guid]

    def rest_value(self, js, axis: int) -> float:
        r = self.rest.get(js.get_instance_id(), [])
        return r[axis] if axis < len(r) else 0.0

    def is_down(self, b: dict) -> bool:
        k, i = b["kind"], b["index"]
        for js in self.matching(b):
            if k == "button":
                if i < js.get_numbuttons() and js.get_button(i):
                    return True
            elif k == "hat":
                if i < js.get_numhats():
                    hx, hy = js.get_hat(i)
                    bx, by = b["value"]
                    if (bx or by) and (bx == 0 or hx == bx) and (by == 0 or hy == by):
                        return True
            elif k == "axis":
                if i < js.get_numaxes():
                    rest = b.get("rest")
                    if rest is None:
                        rest = self.rest_value(js, i)
                    if (js.get_axis(i) - rest) * b["sign"] > AXIS_PRESS:
                        return True
        return False

    def steer_value(self, b: dict | None) -> float:
        """-1 (full left) .. +1 (full right)."""
        if not b:
            return 0.0
        best = 0.0
        i = b["index"]
        for js in self.matching(b):
            if i >= js.get_numaxes():
                continue
            center = b.get("center", "auto")
            if center == "auto":
                center = self.rest_value(js, i)
                if abs(center) > 0.5:  # a pedal resting at one end, not a wheel
                    continue
            v = (js.get_axis(i) - center) * -b["left_sign"]
            if abs(v) > abs(best):
                best = v
        return max(-1.0, min(1.0, best))


class InputMapper:
    """Turns the wheel's state into menu actions: presses, held repeats and steering."""

    REPEAT_DELAY = 0.40
    REPEAT_RATE = 0.11

    def __init__(self, pads: Pads, bindings: dict):
        self.pads = pads
        self.set_bindings(bindings)

    def set_bindings(self, bindings: dict):
        self.bindings = bindings
        self.resync()

    def resync(self):
        """Forget what was held, so nothing fires for a control that was already down."""
        self.prev = {a: self.action_down(a) for a in ACTIONS}
        self.hold = {a: 0.0 for a in ACTIONS}
        s = self.pads.steer_value(self.bindings.get("steer"))
        self.steer_dir = 0 if abs(s) < STEER_DEAD else (1 if s > 0 else -1)
        self.steer_timer = 0.5

    def action_down(self, a: str) -> bool:
        return any(self.pads.is_down(b) for b in self.bindings.get(a, []))

    def combo_down(self) -> bool:
        combo = self.bindings.get("exit_combo") or []
        return bool(combo) and all(self.pads.is_down(b) for b in combo)

    def poll(self, dt: float) -> list:
        out = []
        for a in ACTIONS:
            down = self.action_down(a)
            if down and not self.prev[a]:
                out.append(a)
                self.hold[a] = 0.0
            elif down and a in REPEATING:
                self.hold[a] += dt
                if self.hold[a] >= self.REPEAT_DELAY:
                    out.append(a)
                    self.hold[a] -= self.REPEAT_RATE
            self.prev[a] = down

        s = self.pads.steer_value(self.bindings.get("steer"))
        mag = abs(s)
        if mag < STEER_DEAD:
            self.steer_dir = 0
        else:
            d = 1 if s > 0 else -1
            if d != self.steer_dir:
                self.steer_dir = d
                out.append("right" if d > 0 else "left")
                self.steer_timer = 0.38
            else:
                self.steer_timer -= dt
                if self.steer_timer <= 0:
                    out.append("right" if d > 0 else "left")
                    t = min(1.0, (mag - STEER_DEAD) / (1 - STEER_DEAD))
                    self.steer_timer = 0.30 - 0.25 * t  # the further you turn, the faster it scrolls
        return out


LEARN_STEPS = [
    ("steer", "Turn the wheel to the LEFT", "Then let it come back to the centre."),
    ("prev_tab", "Press the control for the PREVIOUS system", "The left paddle shifter works well."),
    ("next_tab", "Press the control for the NEXT system", "The right paddle shifter works well."),
    ("select", "Press the control that STARTS a game", "A button, or press a pedal all the way."),
    ("back", "Press the button that opens the MENU", "It also goes back."),
    ("exit_combo", "Hold the buttons that QUIT a running game",
     "Two buttons together is safest. Hold them, then let go."),
]


class Learner:
    """Wheel setup: one step per control. A step with no input before its time runs out keeps its old binding."""

    TIMEOUT = 12.0

    def __init__(self, pads: Pads):
        self.pads = pads
        self.step = 0
        self.result: dict = {}
        self.done = False
        self.steer_axis = None  # (guid, index), left out of later steps
        self.last_capture = ""
        self._begin()

    @property
    def current(self):
        return LEARN_STEPS[self.step]

    def _begin(self):
        self.time_left = self.TIMEOUT
        self.phase = "wait"
        self.pending = None
        self.release_left = 0.0
        self.held_max: set = set()
        self.base_axes, self.base_buttons, self.base_hats = {}, set(), {}
        for js in self.pads.devices():
            iid = js.get_instance_id()
            for a in range(js.get_numaxes()):
                self.base_axes[(iid, a)] = js.get_axis(a)
            for b in range(js.get_numbuttons()):
                if js.get_button(b):
                    self.base_buttons.add((iid, b))
            for h in range(js.get_numhats()):
                self.base_hats[(iid, h)] = tuple(js.get_hat(h))

    def skip(self):
        self.last_capture = "skipped"
        self._advance()

    def _advance(self):
        self.step += 1
        if self.step >= len(LEARN_STEPS):
            self.done = True
        else:
            self._begin()

    def _new_input(self, steer_step: bool):
        for js in self.pads.devices():
            iid, guid, name = js.get_instance_id(), js.get_guid(), js.get_name()
            if not steer_step:
                for b in range(js.get_numbuttons()):
                    if js.get_button(b) and (iid, b) not in self.base_buttons:
                        return {"kind": "button", "guid": guid, "name": name, "index": b}
                for h in range(js.get_numhats()):
                    v = tuple(js.get_hat(h))
                    if v != (0, 0) and v != self.base_hats.get((iid, h)):
                        return {"kind": "hat", "guid": guid, "name": name, "index": h, "value": list(v)}
            for a in range(js.get_numaxes()):
                if not steer_step and self.steer_axis == (guid, a):
                    continue
                base = self.base_axes.get((iid, a), 0.0)
                d = js.get_axis(a) - base
                if abs(d) > (0.5 if steer_step else 0.6):
                    sign = 1 if d > 0 else -1
                    if steer_step:
                        return {"kind": "steer", "guid": guid, "name": name, "index": a,
                                "left_sign": sign, "center": round(base, 3)}
                    return {"kind": "axis", "guid": guid, "name": name, "index": a,
                            "sign": sign, "rest": round(base, 3)}
        return None

    def _pending_active(self) -> bool:
        p = self.pending
        if p["kind"] == "steer":
            return abs(self.pads.steer_value(p)) > 0.15
        return self.pads.is_down(p)

    def update(self, dt: float):
        if self.done:
            return
        key = self.current[0]
        if self.phase == "release":
            self.release_left -= dt
            if not self._pending_active() or self.release_left <= 0:
                self._advance()
            return
        if key == "exit_combo":
            self._update_combo(dt)
            return
        cap = self._new_input(steer_step=(key == "steer"))
        if cap:
            if key == "steer":
                self.steer_axis = (cap["guid"], cap["index"])
                self.result[key] = cap
            else:
                self.result[key] = [cap]
            self.last_capture = describe(cap)
            self.pending = cap
            self.phase = "release"
            self.release_left = 3.0
            return
        self.time_left -= dt
        if self.time_left <= 0:
            self.skip()

    def _update_combo(self, dt: float):
        held = set()
        for js in self.pads.devices():
            iid = js.get_instance_id()
            for b in range(js.get_numbuttons()):
                if js.get_button(b) and (iid, b) not in self.base_buttons:
                    held.add((js.get_guid(), js.get_name(), b))
        if held:
            if len(held) > len(self.held_max):
                self.held_max = held
        elif self.held_max:
            combo = [{"kind": "button", "guid": g, "name": n, "index": b} for g, n, b in sorted(self.held_max)]
            self.result["exit_combo"] = combo
            self.last_capture = " + ".join(describe(b) for b in combo)
            self._advance()
        else:
            self.time_left -= dt
            if self.time_left <= 0:
                self.skip()


# ---------------------------------------------------------------------------
# Drawing helpers

_fonts: dict = {}
_text_cache: dict = {}


def font(size: int, bold: bool = False) -> pygame.font.Font:
    key = (size, bold)
    if key not in _fonts:
        _fonts[key] = pygame.font.SysFont("segoeui,arial,helvetica,dejavusans", size, bold=bold)
    return _fonts[key]


def text(s: str, size: int, color=TEXT, bold: bool = False) -> pygame.Surface:
    key = (s, size, color, bold)
    surf = _text_cache.get(key)
    if surf is None:
        if len(_text_cache) > 600:
            _text_cache.clear()
        surf = font(size, bold).render(s, True, color)
        _text_cache[key] = surf
    return surf


def wrap(s: str, size: int, width: int, bold: bool = False) -> list:
    f = font(size, bold)
    lines, line = [], ""
    for word in s.split():
        trial = f"{line} {word}".strip()
        if f.size(trial)[0] <= width or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def hex_color(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def mix(a, b, t: float):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def rounded(surf: pygame.Surface, radius: int) -> pygame.Surface:
    out = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
    out.blit(surf, (0, 0))
    mask = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
    pygame.draw.rect(mask, (255, 255, 255, 255), mask.get_rect(), border_radius=radius)
    out.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    return out


def blit_center(dst, surf, cx, y):
    dst.blit(surf, (cx - surf.get_width() // 2, y))


# ---------------------------------------------------------------------------
# The launcher


class UpdateRunner:
    """Checks and applies launcher.json's "updates" on a thread, so the menu is usable at once."""

    def __init__(self, sources: list):
        self.sources = sources
        self.lock = threading.Lock()
        self.message, self.fraction = "Checking for updates", None
        self.installing = False  # files are being replaced: no game may start
        self.results: list | None = None
        self.mods: dict = {}  # source id -> mods.Status
        self.reported = False
        self.thread = threading.Thread(target=self.work, name="updates", daemon=True)

    def start(self):
        self.thread.start()

    def status(self, msg: str, frac=None):
        with self.lock:
            self.message, self.fraction = msg, frac
            self.installing = msg.startswith(("Downloading", "Installing", "Updating"))

    def work(self):
        try:
            results = updater.run_updates(self.sources, APP_DIR, UPDATES_PATH, self.status, startup=True)
        except Exception as e:  # never take the launcher down
            log(f"updates: {e!r}")
            results = []
        for r in results:
            if r.action != "not installed":
                log("updates: " + updater.describe(r))
        found = check_mods(self.sources, self.status)
        with self.lock:
            self.mods = found
            self.results, self.installing = results, False

    @property
    def done(self) -> bool:
        return self.results is not None

    def summary(self) -> str:
        changed = [r for r in self.results or [] if r.action == "updated"]
        failed = [r for r in self.results or [] if r.action == "failed" and "reach GitHub" not in r.detail]
        waiting = [r for r in self.results or [] if r.action == "available"]
        parts = [f"Updated {r.source.name} to {r.new_tag}" for r in changed]
        parts += [f"{r.source.name} update failed (see launcher.log)" for r in failed]
        if waiting:
            parts.append(f"{len(waiting)} update{'s' if len(waiting) > 1 else ''} ready to install: see the Menu")
        return " · ".join(parts)

    def wait(self, timeout: float = 300):
        if self.thread.is_alive():
            self.thread.join(timeout)


def check_mods(sources: list, status=lambda msg, frac=None: None) -> dict:
    """The add-ons of every installed source that has some (mods.py): source id -> mods.Status."""
    out = {}
    try:
        state = updater.load_state(UPDATES_PATH)
        for d in sources:
            src = updater.Source.from_dict(d) if isinstance(d, dict) else d
            if src.mods and src.enabled and updater.is_installed(src, APP_DIR):
                status(f"Checking {src.name} mods", None)
                st = mods.check(src, APP_DIR, state)
                out[src.id] = st
                log(f"mods: {src.name}: {st.summary()}" + (f" ({st.failed})" if st.failed else ""))
        updater.save_state(UPDATES_PATH, state)
    except Exception as e:  # never take the launcher down
        log(f"mods: {e!r}")
    return out


class Job:
    """One background task (an install, an update, a picture download) with a status line."""

    def __init__(self, title: str, fn):
        self.title, self.fn = title, fn
        self.lock = threading.Lock()
        self.message, self.fraction = title, None
        self.installing = False
        self.result = None
        self.finished = False
        self.thread = threading.Thread(target=self.work, name="job", daemon=True)

    def start(self) -> "Job":
        self.thread.start()
        return self

    def status(self, msg: str, frac=None):
        with self.lock:
            self.message, self.fraction = msg, frac
            self.installing = msg.startswith(("Downloading", "Installing", "Updating"))

    def work(self):
        try:
            result = self.fn(self.status)
        except Exception as e:  # never take the launcher down
            log(f"{self.title}: {e!r}")
            result = f"{self.title}: {e}"
        with self.lock:
            self.result, self.finished, self.installing = result, True, False

    def wait(self, timeout: float = 300):
        if self.thread.is_alive():
            self.thread.join(timeout)


class App:
    def __init__(self, windowed: bool = False, headless: bool = False):
        self.headless = headless
        self.config = load_config()
        flags = 0 if headless else pygame.SCALED
        self.fullscreen = bool(self.config.settings.get("start_fullscreen", True)) and not windowed and not headless
        if self.fullscreen:
            flags |= pygame.FULLSCREEN
        if not headless:
            try:  # before the window opens, so its taskbar button has it from the start
                pygame.display.set_icon(pygame.transform.smoothscale(pygame.image.load(str(ICON_PATH)), (64, 64)))
            except (pygame.error, FileNotFoundError):
                pass
        self.screen = pygame.display.set_mode((W, H), flags)
        pygame.display.set_caption("ArcadeRacers")
        pygame.mouse.set_visible(False)
        self.clock = pygame.time.Clock()

        self.pads = Pads()
        self.pads.open_all()
        self.input = InputMapper(self.pads, effective_bindings(load_saved_bindings()))

        self.state = "browse"
        self.alive = True
        self.spring = spring_mod.Spring(self.config.settings.get("spring_device") or "", log=log)
        self.spring.failed = headless
        self.mod_status: dict = {}  # source id -> mods.Status
        self.art_style = self.config.settings.get("pictures", "best")
        if self.art_style not in artwork.STYLES:
            self.art_style = "best"
        self.springs: dict = {}
        self.crt_on = False  # the CRT filter, for every game of its era
        self.crt_games: dict = {}  # game id -> on or off, where you chose differently
        self.springs_on = bool(self.config.settings.get("springs", True))
        self.run_spring = 0
        self.run_time = 0.0
        self.tab = 0
        self.sel: dict = {}
        self.first_row: dict = {}
        self.row_scroll = 0.0
        self.scroll = 0.0
        self.view = "grid"
        self.menu_index = 0
        self.learner: Learner | None = None
        self.proc: subprocess.Popen | None = None
        self.running_game: Game | None = None
        self.combo_held = 0.0
        self.toast_msg, self.toast_time = "", 0.0
        self.key_actions: list = []
        self.cards: dict = {}
        self.bg_cache: dict = {}
        self.plans_age = 0.0
        self.builds: dict = {}  # game id -> chosen version id, when not the game's own
        self.fallback: dict = {}  # game id -> the version used when its own can't start and you chose none
        self.notice: tuple | None = None  # (title, paragraphs) shown over the menu
        self.menu_top = 0
        self.available: dict = {}  # source id -> updater.Result of an update waiting to be installed
        self.job: Job | None = None  # an install, an update or a picture download running in the background
        self.capture: dict | None = None  # Capture title screens, while it runs
        self.build_tabs()
        self.load_state()
        if not headless:
            crt.take_out(CRT_DIR)  # left beside a game when the launcher was closed before it
        self.refresh_plans()
        self.updates: UpdateRunner | None = None
        if self.config.updates and self.config.settings.get("check_updates", True) and not headless:
            self.updates = UpdateRunner(self.config.updates)
            self.updates.start()

        if not BINDINGS_PATH.exists() and self.pads.devices() and not headless:
            self.start_learn()

    # -- data

    def build_tabs(self):
        present = {g.system for g in self.config.games}
        self.tabs = [{"id": "all", "name": "All games", "color": "#5a6478"}]
        if any(self.multiplayer_anywhere(g) for g in self.config.games):
            self.tabs.append({"id": "multi", "name": "Multiplayer", "color": "#3c8ce0"})
        self.tabs += [s for s in self.config.systems if s["id"] in present]
        self.system_by_id = {s["id"]: s for s in self.config.systems}
        self.tab = min(self.tab, len(self.tabs) - 1)

    def tab_games(self) -> list:
        t = self.tabs[self.tab]["id"]
        if t == "multi":
            return [g for g in self.config.games if self.multiplayer_anywhere(g)]
        return list(self.config.games) if t == "all" else [g for g in self.config.games if g.system == t]

    def rom_lines(self, plan: LaunchPlan | None, start: str) -> list:
        """What the ROM files the details show under the status: what each missing one is, the optional ones that
        aren't there, and for a port that isn't set up, what its own setup will ask for."""
        if not plan:
            return []
        out = []
        if plan.missing:
            said = [f"{n}: {w}" for n, w in plan.missing if w]
            out.append(((" · ".join(said) + " · " if said else "") + f"{start}: the project page", AMBER))
        if plan.optional:
            out.append(("Optional, not there: " + " · ".join(f"{n} ({w})" if w else n for n, w in plan.optional), DIM))
        if plan.needs and not plan.ready and not plan.missing:
            out.append(("It needs " + "; ".join(plan.needs), AMBER))
        return out

    def multiplayer(self, g: Game) -> dict:
        """What the version you'll start offers."""
        return multiplayer_of(self.effective(g), self.config.emulators)

    def multiplayer_anywhere(self, g: Game) -> list:
        """[(version label, what it offers)] for every version of g that has online or local play."""
        out = []
        for _, label, e in game_versions(g, self.config.emulators):
            mp = multiplayer_of(e, self.config.emulators)
            if mp:
                out.append((label, mp))
        return out

    def current_game(self) -> Game | None:
        games = self.tab_games()
        if not games:
            return None
        i = self.sel.get(self.tab, 0) % len(games)
        return games[i]

    def versions(self, g: Game) -> list:
        return game_versions(g, self.config.emulators)

    def default_of(self, g: Game) -> str:
        return g.default if g.default in [v[0] for v in self.versions(g)] else MAIN

    def version_of(self, g: Game) -> str:
        """Your choice; else the game's default, or the first other one that can start when that one can't."""
        chosen = self.builds.get(g.id)
        if chosen in [v[0] for v in self.versions(g)]:
            return chosen
        return self.fallback.get(g.id, self.default_of(g))

    def version_label(self, g: Game) -> str:
        vid = self.version_of(g)
        return next(label for i, label, _ in self.versions(g) if i == vid)

    def effective(self, g: Game) -> Game:
        vid = self.version_of(g)
        return next(eg for i, _, eg in self.versions(g) if i == vid)

    def emu_label(self, emu_id: str) -> str:
        e = self.config.emulators.get(emu_id, {})
        return e.get("short", e.get("name", emu_id))

    def cycle_version(self):
        g = self.current_game()
        ids = [v[0] for v in self.versions(g)] if g else []
        if len(ids) < 2:
            return
        self.set_version([g], ids[(ids.index(self.version_of(g)) + 1) % len(ids)])

    def version_for_all(self):
        """The current game's emulator build for every game that has it."""
        g = self.current_game()
        if not g:
            return
        chosen = self.version_of(g)
        same = [x for x in self.config.games
                if x.emulator == g.emulator and chosen in [MAIN] + build_options(x, self.config.emulators)[1:]]
        self.set_version(same, chosen)
        self.toast(f"{self.version_label(g)} for all {len(same)} games")

    def set_version(self, games: list, vid: str):
        for g in games:
            if vid == self.default_of(g) and g.id not in self.fallback:
                self.builds.pop(g.id, None)
            else:
                self.builds[g.id] = vid
        self.refresh_plans()
        self.save_state()
        caution = self.config.emulators.get(vid, {}).get("caution")
        if caution:
            self.notice = (self.config.emulators[vid].get("caution_title", self.emu_label(vid)),
                           caution if isinstance(caution, list) else [caution])

    def source_of(self, g: Game):
        eg = self.effective(g)
        return self.sources.get(eg.source) if eg.source else None

    def refresh_plans(self):
        self.sources = {u["id"]: updater.Source.from_dict(u) for u in self.config.updates if "id" in u}
        self.fallback = {}
        for g in self.config.games:
            if not g.versions or g.id in self.builds:
                continue
            versions = self.versions(g)
            default = self.default_of(g)
            if not plan_launch(next(e for vid, _, e in versions if vid == default), self.config.emulators).ready:
                ready = [vid for vid, _, e in versions if vid != default and plan_launch(e, self.config.emulators).ready]
                if ready:
                    self.fallback[g.id] = ready[0]
        self.plans = {g.id: plan_launch(self.effective(g), self.config.emulators) for g in self.config.games}
        self.plans_age = 0.0

    def reload(self):
        try:
            self.config = load_config()
        except (OSError, ValueError) as e:
            self.toast(f"launcher.json has an error: {e}")
            return
        self.cards.clear()
        self.build_tabs()
        self.refresh_plans()
        self.toast(f"Reloaded: {len(self.config.games)} games")

    def load_state(self):
        try:
            st = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            st = {}
        self.builds = dict(st.get("builds") or {})
        self.springs = {k: int(v) for k, v in (st.get("springs") or {}).items() if isinstance(v, (int, float))}
        if st.get("pictures") in artwork.STYLES:
            self.art_style = st["pictures"]
        if isinstance(st.get("springs_on"), bool):
            self.springs_on = st["springs_on"]
        self.crt_on = st.get("crt_on") is True
        self.crt_games = {k: v for k, v in (st.get("crt") or {}).items() if isinstance(v, bool)}
        self.view = st.get("view") if st.get("view") in VIEWS else self.config.settings.get("view", "grid")
        if self.view not in VIEWS:
            self.view = "grid"
        tab_ids = [t["id"] for t in self.tabs]
        if st.get("tab") in tab_ids:
            self.tab = tab_ids.index(st["tab"])
            ids = [g.id for g in self.tab_games()]
            if st.get("game") in ids:
                self.sel[self.tab] = ids.index(st["game"])
        self.keep_selection_visible()
        self.row_scroll = float(self.first_row.get(self.tab, 0))
        self.scroll = float(self.sel.get(self.tab, 0))

    def save_state(self):
        if self.headless:
            return
        g = self.current_game()
        st = {"view": self.view, "tab": self.tabs[self.tab]["id"], "game": g.id if g else None, "builds": self.builds,
              "springs": self.springs, "springs_on": self.springs_on,
              "pictures": self.art_style, "crt_on": self.crt_on, "crt": self.crt_games}
        try:
            STATE_PATH.write_text(json.dumps(st, indent=2), encoding="utf-8")
        except OSError:
            pass

    def cycle_art_style(self):
        styles = artwork.STYLES
        self.art_style = styles[(styles.index(self.art_style) + 1) % len(styles)]
        self.cards.clear()
        self.save_state()

    def toggle_view(self):
        self.view = VIEWS[(VIEWS.index(self.view) + 1) % len(VIEWS)]
        self.scroll = float(self.sel.get(self.tab, 0))
        self.keep_selection_visible()
        self.row_scroll = float(self.first_row.get(self.tab, 0))
        self.save_state()

    def toast(self, msg: str):
        self.toast_msg, self.toast_time = msg, 4.0

    def color_of(self, system_id: str):
        return hex_color(self.system_by_id.get(system_id, {}).get("color", "#777777"))

    # -- states

    def start_learn(self):
        self.learner = Learner(self.pads)
        self.state = "learn"

    def finish_learn(self, cancelled: bool):
        if not cancelled and self.learner and self.learner.result:
            saved = load_saved_bindings()
            saved.update(self.learner.result)
            BINDINGS_PATH.write_text(json.dumps(saved, indent=2), encoding="utf-8")
            self.input.set_bindings(effective_bindings(saved))
            self.toast("Wheel set up. Saved to bindings.json")
        elif not cancelled:
            BINDINGS_PATH.write_text("{}", encoding="utf-8")  # don't ask again at every start
            self.toast("Nothing pressed: keeping the default buttons")
        else:
            self.toast("Wheel setup cancelled")
        self.learner = None
        self.state = "browse"
        self.input.resync()

    def launch(self, game: Game):
        if (self.updates and self.updates.installing) or (self.job and self.job.installing):
            self.toast("Installing an update: one moment")
            return
        plan = plan_launch(self.effective(game), self.config.emulators)
        self.plans[game.id] = plan
        if not plan.ready:
            if plan.url:
                webbrowser.open(plan.url)
                self.toast(f"{plan.problem} (its project page is open in your browser)" if plan.missing
                           else f"Opened {game.title}'s project page in your browser")
            else:
                self.toast(plan.problem or "Can't start this game")
            return
        try:
            for change in prepare_launch(plan):
                log(f"{game.id}: {change}")
        except (OSError, ValueError) as e:
            log(f"{game.id}: couldn't update paths: {e}")
        eg = self.effective(game)
        kind = spring_kind(eg)
        pct = self.spring_of(game) if self.springs_on else 0  # off: the wheel's own spring does it, so MAME adds none
        cmd = plan.cmd + (mame_spring_args(pct) if kind == "mame" else [])
        self.run_spring = pct if kind == "launcher" else 0
        if kind:
            log(f"{game.id}: centring spring {pct}% ({'MAME' if kind == 'mame' else 'held by the launcher'})"
                + ("" if self.springs_on else ", springs are off in the Menu"))
        self.spring.set(0)  # a Menu preview lets go of the wheel before the game starts
        self.spring.failed = self.headless  # try again for this game
        self.run_time = 0.0
        extra, env = self.crt_start(game, eg, plan)
        try:
            self.proc = subprocess.Popen(cmd + extra, cwd=str(plan.cwd), env=env)
        except OSError as e:
            self.run_spring = 0
            crt.take_out(CRT_DIR)
            self.toast(f"Couldn't start {game.title}: {e}")
            return
        self.running_game = game
        self.combo_held = 0.0
        self.state = "running"
        if self.config.settings.get("release_wheel_while_playing"):
            self.pads.close_all()
        self.set_window_visible(False)

    def crt_start(self, game: Game, eg: Game, plan: LaunchPlan) -> tuple:
        """(arguments to add, environment) for a start with the CRT filter; nothing and None without it.
        When the filter can't go in, the game still starts, and launcher.log says why."""
        crt.take_out(CRT_DIR)
        if not self.crt_of(game):
            return [], None
        spec = crt_spec(game, eg, self.config.emulators)
        w, h = crt.screen_size()
        try:
            env = crt.put_in(CRT_DIR, f"{game.id}-{self.version_of(game)}", Path(plan.cmd[0]), spec, w, h)
            extra = [str(a).format(width=w, height=h) for a in spec.get("args", [])]
        except (crt.CrtError, OSError, KeyError, IndexError, ValueError) as e:
            log(f"{game.id}: no CRT filter: {e}")
            self.toast(f"Started without the CRT filter: {e}")
            crt.take_out(CRT_DIR)
            return [], None
        log(f"{game.id}: CRT filter, {spec['lines']} lines, through {spec['dll']}")
        return extra, {**os.environ, **env}

    def game_ended(self, killed: bool):
        title = self.running_game.title if self.running_game else "The game"
        self.proc, self.running_game = None, None
        self.run_spring = 0
        crt.take_out(CRT_DIR)  # if it's still in use, update() tries again
        self.spring.set(0)
        if not self.pads.devices():
            self.pads.open_all()
        self.set_window_visible(True)
        self.state = "browse"
        self.refresh_plans()
        self.input.resync()
        if killed:
            self.toast(f"Closed {title}")

    def set_window_visible(self, visible: bool):
        if self.headless:
            return
        try:
            win = pygame.Window.from_display_module()
            if visible:
                win.show()
                win.restore()
                win.focus()
            else:
                win.hide()
        except (AttributeError, pygame.error):
            if not visible:
                pygame.display.iconify()

    def toggle_fullscreen(self):
        pygame.display.toggle_fullscreen()
        self.fullscreen = not self.fullscreen

    # -- events

    KEYMAP = {
        pygame.K_LEFT: "left", pygame.K_a: "left",
        pygame.K_RIGHT: "right", pygame.K_d: "right",
        pygame.K_UP: "up", pygame.K_w: "up",
        pygame.K_DOWN: "down", pygame.K_s: "down",
        pygame.K_PAGEUP: "prev_tab", pygame.K_q: "prev_tab",
        pygame.K_PAGEDOWN: "next_tab", pygame.K_e: "next_tab",
        pygame.K_RETURN: "select", pygame.K_KP_ENTER: "select", pygame.K_SPACE: "select",
        pygame.K_ESCAPE: "back", pygame.K_BACKSPACE: "back",
    }

    def handle_event(self, ev):
        if ev.type == pygame.QUIT:
            self.quit()
        elif ev.type == pygame.JOYDEVICEADDED:
            self.spring.failed = self.headless  # a wheel plugged in later can take the spring
            if not (self.state == "running" and self.config.settings.get("release_wheel_while_playing")):
                self.pads.add(ev.device_index)
                self.input.resync()
        elif ev.type == pygame.JOYDEVICEREMOVED:
            self.pads.remove(ev.instance_id)
        elif ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_F11:
                self.toggle_fullscreen()
            elif ev.key == pygame.K_F2 and self.state == "browse":
                self.start_learn()
            elif self.state == "learn":
                if ev.key == pygame.K_ESCAPE:
                    self.finish_learn(cancelled=True)
                elif ev.key in (pygame.K_RETURN, pygame.K_SPACE):
                    self.learner.skip()
            elif ev.key in self.KEYMAP:
                self.key_actions.append(self.KEYMAP[ev.key])

    def update(self, dt: float):
        if self.toast_time > 0:
            self.toast_time -= dt
        if self.state == "running":
            self.run_time += dt
        self.spring.set(self.wanted_spring() / 100.0)
        if self.updates and self.updates.done and not self.updates.reported:
            self.updates.reported = True
            self.available = {r.source.id: r for r in self.updates.results if r.action == "available"}
            self.mod_status.update(self.updates.mods)
            self.refresh_plans()
            if msg := self.updates.summary():
                self.toast(msg)
        if self.job and self.job.finished:
            job, self.job = self.job, None
            for r in job.result if isinstance(job.result, list) else [job.result]:
                if isinstance(r, updater.Result) and r.action in ("updated", "installed", "started", "current"):
                    self.available.pop(r.source.id, None)
            self.cards.clear()
            self.refresh_plans()
            msgs = [updater.describe(r) if isinstance(r, updater.Result) else str(r)
                    for r in (job.result if isinstance(job.result, list) else [job.result]) if r]
            if msgs:
                self.toast(" · ".join(msgs))
        if self.state == "capture":
            actions = self.input.poll(dt) + self.key_actions
            self.key_actions = []
            self.update_capture(dt, actions)
            return

        if self.state == "running":
            if self.proc is None or self.proc.poll() is not None:
                self.game_ended(killed=False)
                return
            if self.input.combo_down():
                self.combo_held += dt
                if self.combo_held >= float(self.config.settings.get("exit_hold_seconds", 1.5)):
                    kill_tree(self.proc)
                    try:
                        self.proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        pass
                    self.game_ended(killed=True)
            else:
                self.combo_held = 0.0
            return

        if self.state == "learn":
            self.learner.update(dt)
            if self.learner.done:
                self.finish_learn(cancelled=False)
            return

        actions = self.input.poll(dt) + self.key_actions
        self.key_actions = []
        for a in actions:
            if self.state == "browse":
                self.browse_action(a)
            elif self.state == "menu" and self.notice:
                if a in ("select", "back"):
                    self.notice = None
            elif self.state == "menu":
                self.menu_action(a)

        self.plans_age += dt
        if self.plans_age > 5.0:
            self.refresh_plans()
            if not self.headless:
                crt.take_out(CRT_DIR)

    def browse_action(self, a: str):
        games = self.tab_games()
        n = len(games)
        i = self.sel.get(self.tab, 0)
        if self.view == "carousel" and a in ("up", "down"):
            a = "prev_tab" if a == "up" else "next_tab"
        if a in ("left", "right") and n:
            # Steering runs through the games in order (in the grid, reading order), wrapping at the ends.
            j = (i + (1 if a == "right" else -1)) % n
            if abs(j - i) > 1:  # wrapped: jump instead of sliding past every game
                self.scroll = float(j)
            self.sel[self.tab] = j
        elif a == "up" and n and i >= COLS:
            self.sel[self.tab] = i - COLS
        elif a == "down" and n:
            if i + COLS < n:
                self.sel[self.tab] = i + COLS
            elif i // COLS < (n - 1) // COLS:  # the row below is shorter
                self.sel[self.tab] = n - 1
        elif a in ("prev_tab", "next_tab"):
            self.tab = (self.tab + (1 if a == "next_tab" else -1)) % len(self.tabs)
            self.row_scroll = float(self.first_row.get(self.tab, 0))
            self.scroll = float(self.sel.get(self.tab, 0))
        elif a == "select":
            g = self.current_game()
            if g:
                self.save_state()
                self.launch(g)
        elif a == "back":
            self.state = "menu"
            self.menu_index = 0
        self.keep_selection_visible()

    def keep_selection_visible(self):
        n = len(self.tab_games())
        rows = max(1, math.ceil(n / COLS))
        sel_row = self.sel.get(self.tab, 0) // COLS
        first = self.first_row.get(self.tab, 0)
        if sel_row < first:
            first = sel_row
        elif sel_row >= first + ROWS_VISIBLE:
            first = sel_row - ROWS_VISIBLE + 1
        self.first_row[self.tab] = max(0, min(first, rows - ROWS_VISIBLE))

    def menu_items(self) -> list:
        g = self.current_game()
        items = [("Back to games", lambda: setattr(self, "state", "browse"))]
        if g:
            eg = self.effective(g)
            if len(self.versions(g)) > 1:
                items.append((f"Version: {self.version_label(g)}", self.cycle_version))
                alts = build_options(g, self.config.emulators)
                family = self.config.emulators.get(g.emulator, {}).get("family") if g.emulator else None
                if family and len(alts) > 1 and self.version_of(g) in [MAIN] + alts[1:]:
                    items.append((f"Use {self.version_label(g)} for all {family} games", self.version_for_all))
            src = self.source_of(g)
            if src:
                if src.id in self.available and src.self_update:
                    r = self.available[src.id]
                    items.append((f"Update {src.name} to {r.new_tag} (in the game)",
                                  lambda: (self.launch(g), self.toast(src.self_update))))
                elif src.id in self.available:
                    r = self.available[src.id]
                    items.append((f"Update {src.name} to {r.new_tag}", lambda: self.start_install(src, r.release)))
                elif not src.only_if_installed and not updater.is_installed(src, APP_DIR):
                    items.append((f"Install {src.name}", lambda: self.start_install(src)))
            if src and src.mods and updater.is_installed(src, APP_DIR):
                items += self.mod_items(src)
            if spring_kind(eg) and self.springs_on:
                items.append((f"Centring spring: {self.spring_of(g)}%", lambda: self.step_spring(g)))
            if crt_spec(g, eg, self.config.emulators) and crt.installed(CRT_DIR):
                items.append((f"CRT filter: {'on' if self.crt_of(g) else 'off'}", lambda: self.toggle_crt(g)))
            url = eg.url or (self.config.emulators.get(eg.emulator, {}).get("url") if eg.emulator else None)
            if url:
                items.append(("Open its project page", lambda: self.open_page(url)))
        if self.available:
            items.append((f"Install all updates ({len(self.available)})", self.install_all))
        items += [
            ("Download pictures (libretro)", self.download_pictures),
            ("Capture this game's title screen", lambda: self.start_capture([g] if g else [])),
            ("Capture missing title screens", self.capture_missing),
            ("Set up wheel", self.start_learn),
            (f"Centring springs: {'on, set per game' if self.springs_on else 'off, the wheel does it'}", self.toggle_springs),
            (f"CRT filter for all tube-era games: {'on' if self.crt_on else 'off'}", self.toggle_crt_all)
            if crt.installed(CRT_DIR) else ("Install the CRT filter (ReShade + CRT Royale)", self.install_crt),
            (f"View: {self.view}", self.toggle_view),
            (f"Pictures: {artwork.STYLE_NAMES[self.art_style]}", self.cycle_art_style),
            ("Reload launcher.json", lambda: (self.reload(), setattr(self, "state", "browse"))),
            (f"Fullscreen: {'on' if self.fullscreen else 'off'}", self.toggle_fullscreen),
            ("Quit launcher", self.quit),
        ]
        return items

    # -- CRT filter

    def crt_of(self, g: Game) -> bool:
        """Whether g starts with the CRT filter: your choice for it, else the one for all games."""
        return (self.crt_games.get(g.id, self.crt_on) and crt.installed(CRT_DIR)
                and crt_spec(g, self.effective(g), self.config.emulators) is not None)

    def toggle_crt(self, g: Game):
        on = not self.crt_of(g)
        if on == self.crt_on:
            self.crt_games.pop(g.id, None)
        else:
            self.crt_games[g.id] = on
        self.save_state()

    def toggle_crt_all(self):
        self.crt_on = not self.crt_on
        self.crt_games.clear()
        self.save_state()

    def install_crt(self):
        if self.busy():
            return
        self.job = Job("CRT filter", lambda status: crt.install(CRT_DIR, status)).start()
        self.state = "browse"

    # -- centring spring

    def spring_of(self, g: Game) -> int:
        """Your setting for this game; else its own default in launcher.json; else the launcher's default."""
        if g.id in self.springs:
            return self.springs[g.id]
        eg = self.effective(g)
        if eg.spring is not None:
            return int(eg.spring)
        if spring_kind(eg) == "mame":
            return round(MAME_SPRING * 80)  # what the FFB build gave these games before: 60% at gain 80
        return int(self.config.settings.get("spring_default", 40))

    def step_spring(self, g: Game):
        v = self.spring_of(g) + SPRING_STEP
        self.springs[g.id] = 0 if v > 100 else v
        self.save_state()

    def toggle_springs(self):
        self.springs_on = not self.springs_on
        self.save_state()

    def wanted_spring(self) -> int:
        if self.state == "running":
            # later than the game: a game that takes the wheel's force feedback for itself gets it first, and
            # then the spring can't open (logged), rather than the game losing its wheel to the launcher
            late = self.run_time >= float(self.config.settings.get("spring_delay_seconds", 10))
            return self.run_spring if late else 0
        if self.state == "menu":
            items = self.menu_items()
            if 0 <= self.menu_index < len(items) and items[self.menu_index][0].startswith("Centring spring:"):
                g = self.current_game()
                return self.spring_of(g) if g else 0  # feel it on the wheel while you set it
        return 0

    # -- installs, updates and pictures

    def busy(self) -> bool:
        if self.job and not self.job.finished:
            self.toast(f"Wait: {self.job.title} is still running")
            return True
        return False

    def start_install(self, src, rel=None):
        if self.busy():
            return

        def work(status):
            state = updater.load_state(UPDATES_PATH)
            r = rel
            if r is None:
                r = updater.latest_release(src) if src.kind == "release" else updater.Release("latest")
            res = updater.apply(src, r, APP_DIR, state, status)
            if res.action in ("updated", "installed"):
                updater.save_state(UPDATES_PATH, state)
            log("updates: " + updater.describe(res))
            return res

        self.job = Job(src.name, work).start()
        self.state = "browse"

    def install_all(self):
        if self.busy():
            return
        todo = [(self.sources[sid], r.release) for sid, r in self.available.items()
                if sid in self.sources and not self.sources[sid].self_update]  # those update in the game

        def work(status):
            out = []
            for src, rel in todo:
                state = updater.load_state(UPDATES_PATH)
                res = updater.apply(src, rel, APP_DIR, state, status)
                if res.action in ("updated", "installed"):
                    updater.save_state(UPDATES_PATH, state)
                log("updates: " + updater.describe(res))
                out.append(res)
            return out

        self.job = Job("Updates", work).start()
        self.state = "browse"

    def mod_items(self, src) -> list:
        st = self.mod_status.get(src.id)
        if st is None:
            return [(f"Check for {src.name} mods", lambda: self.start_mods(src, []))]
        items = []
        if st.new:
            names = ", ".join(m.folder for m in st.new[:3]) + ("…" if len(st.new) > 3 else "")
            items.append((f"Install {len(st.new)} new mod{'s' if len(st.new) > 1 else ''} ({names})",
                          lambda: self.start_mods(src, st.new)))
        if st.updates:
            items.append((f"Update {len(st.updates)} mod{'s' if len(st.updates) > 1 else ''}",
                          lambda: self.start_mods(src, st.updates)))
        if gb := src.mods.get("gamebanana"):
            items.append((f"Mods: {st.summary()} · open GameBanana",
                          lambda: self.open_page(f"https://gamebanana.com/games/{gb}")))
        return items

    def start_mods(self, src, todo: list):
        """Installs todo (mods.Mod), then checks again; with nothing to install it only checks."""
        if self.busy():
            return

        def work(status):
            out = []
            state = updater.load_state(UPDATES_PATH)
            for m in todo:
                try:
                    out.append(mods.install(m, src, APP_DIR, state, status))
                    updater.save_state(UPDATES_PATH, state)
                except updater.UpdateError as e:
                    out.append(f"couldn't install {m.name}: {e}")
                log(f"mods: {out[-1]}")
            status(f"Checking {src.name} mods", None)
            st = mods.check(src, APP_DIR, state)
            updater.save_state(UPDATES_PATH, state)
            self.mod_status[src.id] = st
            return out or [f"{src.name} mods: {st.summary()}" + (f" ({st.failed})" if st.failed else "")]

        self.job = Job(f"{src.name} mods", work).start()
        self.state = "browse"

    def open_page(self, url: str):
        webbrowser.open(url)
        self.toast(f"Opened {url}")

    def download_pictures(self):
        if self.busy():
            return
        games = [g for g in self.config.games if g.libretro]

        def work(status):
            got = 0
            for i, g in enumerate(games):
                status(f"Pictures: {g.title}", i / max(1, len(games)))
                if artwork.download_libretro(ART_DIR, g.id, g.libretro):
                    got += 1
            return (f"Downloaded {got} pictures from libretro" +
                    (f" ({len(games) - got} not found)" if got < len(games) else "") +
                    ". Capture title screens for the rest")

        self.job = Job("Pictures", work).start()
        self.state = "browse"

    def capture_missing(self):
        missing = []
        for g in self.config.games:
            art = artwork.find_art(ART_DIR, g.id)
            if art is None or art.parent.name == "libretro":
                missing.append(g)
        self.start_capture(missing)

    # Capture title screens: each game starts, waits for its title screen, has its window's picture taken and is
    # closed. Between games the launcher comes back for a few seconds. Esc (whichever window is in front), the Menu
    # button or the quit combo stops the whole run. Taking the picture and closing a game never hold up the
    # launcher: a game that stops answering is closed after a time limit and the run goes on.
    CAPTURE_GRAB_LIMIT = 20.0  # seconds a window may take to give its picture
    CAPTURE_CLOSE_LIMIT = 10.0  # seconds a game may take to close

    def start_capture(self, games: list):
        if self.headless or os.name != "nt" or self.busy():
            return
        ready = [g for g in games if self.plans.get(g.id) and self.plans[g.id].ready]
        if not ready:
            self.toast("Nothing to capture: none of these games is ready to start")
            return
        self.capture = {"queue": ready, "proc": None, "game": None, "phase": "gap", "t": 0.0, "wait": 0.0,
                        "tries": 0, "held": 0.0, "made": 0, "tried": 0, "total": len(ready), "stopped": False,
                        "gap": self.capture_gap(), "grab": None, "grab_t": 0.0, "esc": artwork.key_down(0x1B)}
        self.input.resync()
        self.state = "capture"

    def capture_gap(self) -> float:
        return float(self.config.settings.get("capture_gap_seconds", 3))

    def capture_stop_wanted(self, c: dict, actions: list, dt: float) -> bool:
        esc = artwork.key_down(0x1B)  # VK_ESCAPE
        pressed, c["esc"] = esc and not c["esc"], esc
        c["held"] = c["held"] + dt if self.input.combo_down() else 0.0
        return (pressed or "back" in actions
                or c["held"] >= float(self.config.settings.get("exit_hold_seconds", 1.5)))

    def stop_capture(self):
        c = self.capture
        if not c or c["stopped"]:
            return
        c["stopped"] = True
        c["queue"].clear()
        log(f"capture: stopped after {c['tried']} of {c['total']}")
        self.set_window_visible(True)
        if c["proc"] is not None and c["phase"] != "closing":
            self.close_capture_game()

    def close_capture_game(self):
        c = self.capture
        try:
            artwork.kill_tree_async(c["proc"].pid)
        except OSError as e:
            log(f"capture {c['game'].id}: couldn't close it: {e}")
        c.update(phase="closing", t=0.0)

    def update_capture(self, dt: float, actions: list = ()):
        c = self.capture
        if not c["stopped"] and self.capture_stop_wanted(c, list(actions), dt):
            self.stop_capture()
        phase = c["phase"]
        if phase == "closing":
            c["t"] += dt
            if c["proc"].poll() is None and c["t"] < self.CAPTURE_CLOSE_LIMIT:
                return
            if c["proc"].poll() is None:
                log(f"capture {c['game'].id}: still running {self.CAPTURE_CLOSE_LIMIT:.0f} s after closing it")
            c.update(proc=None, phase="gap", gap=self.capture_gap())
            self.set_window_visible(True)
            return
        if phase == "gap":
            if c["stopped"] or not c["queue"]:
                self.finish_capture()
                return
            c["gap"] -= dt
            if c["gap"] > 0:
                return
            g = c["queue"].pop(0)
            plan = plan_launch(self.effective(g), self.config.emulators)
            try:
                prepare_launch(plan)
                proc = subprocess.Popen(plan.cmd, cwd=str(plan.cwd))
            except (OSError, ValueError) as e:
                log(f"capture {g.id}: couldn't start: {e}")
                return
            c.update(proc=proc, game=g, phase="game", t=0.0, tries=0,
                     wait=float(g.capture_after or self.config.settings.get("capture_seconds", 30)))
            c["tried"] += 1
            self.set_window_visible(False)
            return
        c["t"] += dt
        if phase == "grab":
            th, box = c["grab"]
            if th.is_alive():
                if c["t"] - c["grab_t"] > self.CAPTURE_GRAB_LIMIT:
                    log(f"capture {c['game'].id}: its window isn't answering; closed it")
                    self.close_capture_game()
                return
            shot = box.get("shot")
            if "error" in box:
                log(f"capture {c['game'].id}: {box['error']!r}")
            if shot and not artwork.mostly_black(shot[2]):
                self.save_capture(c["game"], shot)
                c["made"] += 1
            elif c["tries"] < 2:  # not up yet, or black: give it a little longer
                c["tries"] += 1
                c["wait"] = c["t"] + 8
                c["phase"] = "game"
                return
            else:
                log(f"capture {c['game'].id}: no picture (no window, or only black)")
            self.close_capture_game()
            return
        if c["proc"].poll() is not None:
            log(f"capture {c['game'].id}: the game closed by itself")
            c.update(proc=None, phase="gap", gap=self.capture_gap())
            self.set_window_visible(True)
            return
        if c["t"] < c["wait"]:
            return
        box: dict = {}
        pid = c["proc"].pid

        def grab():
            try:
                box["shot"] = artwork.capture_process(pid)
            except (OSError, AttributeError, ValueError) as e:
                box["error"] = e

        th = threading.Thread(target=grab, daemon=True)
        c.update(phase="grab", grab=(th, box), grab_t=c["t"])
        th.start()

    def save_capture(self, g: Game, shot: tuple):
        w, h, data = shot
        surf = pygame.image.frombuffer(data, (w, h), "BGRA").copy()
        if w > 960:
            surf = pygame.transform.smoothscale(surf, (960, max(1, round(h * 960 / w))))
        out = ART_DIR / "captured" / f"{g.id}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        pygame.image.save(surf, str(out))
        log(f"capture {g.id}: saved {out}")

    def finish_capture(self):
        c, self.capture = self.capture, None
        self.state = "browse"
        self.set_window_visible(True)
        self.cards.clear()
        self.input.resync()
        msg = f"Captured {c['made']} of {c['tried']} title screens"
        if c["stopped"]:
            msg = f"Stopped: captured {c['made']} of {c['total']} title screens"
        self.toast(msg + (" (see launcher.log)" if c["made"] < c["tried"] else ""))

    def quit(self):
        if self.capture and self.capture["proc"] is not None:
            self.close_capture_game()
        self.spring.close()
        self.save_state()
        self.alive = False

    def menu_action(self, a: str):
        items = self.menu_items()
        self.menu_index = min(self.menu_index, len(items) - 1)
        if a in ("left", "up", "prev_tab"):
            self.menu_index = (self.menu_index - 1) % len(items)
        elif a in ("right", "down", "next_tab"):
            self.menu_index = (self.menu_index + 1) % len(items)
        elif a == "select":
            items[self.menu_index][1]()
        elif a == "back":
            self.state = "browse"

    # -- drawing

    def background(self, color) -> pygame.Surface:
        surf = self.bg_cache.get(color)
        if surf is None:
            surf = pygame.Surface((W, H))
            surf.fill(BG)
            glow = pygame.Surface((W, H), pygame.SRCALPHA)
            for r in range(520, 0, -20):
                a = int(34 * (1 - r / 520) ** 1.5)
                pygame.draw.circle(glow, (*color, a), (W // 2, 300), r)
            surf.blit(glow, (0, 0))
            for y in range(H - 200, H):  # floor fade
                t = (y - (H - 200)) / 200
                pygame.draw.line(surf, mix(surf.get_at((0, y))[:3], (4, 5, 8), t), (0, y), (W, y))
            self.bg_cache[color] = surf
        return surf

    def card(self, game: Game, w: int = TILE_W, h: int = TILE_H) -> pygame.Surface:
        key = (game.id, w, h, self.art_style)
        surf = self.cards.get(key)
        if surf is not None:
            return surf
        base = pygame.Surface((w, h))
        art = None
        p = artwork.find_art(ART_DIR, game.id, self.art_style)
        if p:
            try:
                art = pygame.image.load(str(p)).convert()
            except pygame.error:
                art = None
        color = self.color_of(game.system)
        if art:
            k = max(w / art.get_width(), h / art.get_height())
            art = pygame.transform.smoothscale(art, (math.ceil(art.get_width() * k), math.ceil(art.get_height() * k)))
            base.blit(art, ((w - art.get_width()) // 2, (h - art.get_height()) // 2))
        else:
            top, bottom = mix(color, (255, 255, 255), 0.08), mix(color, (0, 0, 0), 0.62)
            for y in range(h):
                pygame.draw.line(base, mix(top, bottom, y / h), (0, y), (w, y))
            stripes = pygame.Surface((w, h), pygame.SRCALPHA)
            sx = w / 460
            for k in range(3):  # racing stripes
                x0 = w - 150 * sx + k * 34 * sx
                pygame.draw.polygon(stripes, (255, 255, 255, 26 - k * 6),
                                    [(x0, 0), (x0 + 22 * sx, 0), (x0 - 90 * sx + 22 * sx, h), (x0 - 90 * sx, h)])
            base.blit(stripes, (0, 0))
            pad = max(10, int(w * 0.06))
            size = max(15, int(h * 0.155))
            y = pad - 2
            for line in wrap(game.title.upper(), size, w - 2 * pad, bold=True)[:3]:
                base.blit(text(line, size, (0, 0, 0), True), (pad + 1, y + 2))
                base.blit(text(line, size, TEXT, True), (pad, y))
                y += int(size * 1.2)
            meta_size = max(13, int(h * 0.105))
            if game.year:
                base.blit(text(str(game.year), meta_size, mix(TEXT, color, 0.25)), (pad, h - pad - meta_size - 2))
        surf = rounded(base, max(8, int(h * 0.09)))
        self.cards[key] = surf
        return surf

    def status_color(self, plan: LaunchPlan):
        if plan.ready:
            return GREEN
        return AMBER if plan.url else RED

    def draw_tabs(self):
        names = [t["name"] for t in self.tabs]
        widths = [text(n, 24, TEXT, True).get_width() for n in names]
        gap = 44
        total = sum(widths) + gap * (len(names) - 1)
        x = W // 2 - total // 2
        if total > W - 120:  # keep the current tab on screen
            left = sum(widths[: self.tab]) + gap * self.tab
            x = W // 2 - left - widths[self.tab] // 2
        for i, n in enumerate(names):
            cur = i == self.tab
            surf = text(n, 24, TEXT if cur else FAINT, cur)
            self.screen.blit(surf, (x, 26))
            if cur:
                c = hex_color(self.tabs[i]["color"])
                pygame.draw.rect(self.screen, c, (x, 62, surf.get_width(), 4), border_radius=2)
            x += widths[i] + gap

    def draw_browse(self, dt: float):
        games = self.tab_games()
        g = self.current_game()
        color = self.color_of(g.system) if g else (90, 100, 120)
        self.screen.blit(self.background(color), (0, 0))
        self.draw_tabs()
        if not g:
            blit_center(self.screen, text("No games in this tab", 30, DIM), W // 2, 260)
            return

        sel = self.sel.get(self.tab, 0) % len(games)
        if self.view == "carousel":
            self.draw_carousel(games, sel, dt)
        else:
            self.draw_grid(games, sel, dt)
        self.draw_details(g, sel, len(games))

    def draw_carousel(self, games: list, sel: int, dt: float):
        self.scroll += (sel - self.scroll) * min(1.0, dt * 12)
        if abs(sel - self.scroll) < 0.001:
            self.scroll = float(sel)
        order = sorted(((abs(i - self.scroll), i) for i in range(len(games)) if abs(i - self.scroll) < 3.6),
                       reverse=True)
        for dist, i in order:  # far cards first, so the centre one is on top
            d = i - self.scroll
            scale = max(0.42, 1 - 0.24 * dist)
            cx = W // 2 + int(math.copysign(min(dist, 1) * 405 + max(0, dist - 1) * 215, d))
            if dist < 0.5:
                surf = self.card(games[i], CARD_W, CARD_H)
            else:
                surf = pygame.transform.smoothscale(self.card(games[i], CARD_W, CARD_H),
                                                    (int(CARD_W * scale), int(CARD_H * scale)))
                surf.set_alpha(int(255 - min(1, (dist - 0.5) / 2.5) * 175))
            rect = surf.get_rect(center=(cx, 306))
            if dist < 0.5:
                pygame.draw.rect(self.screen, TEXT, rect.inflate(10, 10), 3, border_radius=22)
            self.screen.blit(surf, rect)
            self.draw_status_dot(games[i], rect, max(4, int(8 * scale)))

    def draw_grid(self, games: list, sel: int, dt: float):
        target = float(self.first_row.get(self.tab, 0))
        self.row_scroll += (target - self.row_scroll) * min(1.0, dt * 14)
        if abs(target - self.row_scroll) < 0.002:
            self.row_scroll = target

        clip = pygame.Rect(0, GRID_TOP - 14, W, ROWS_VISIBLE * ROW_STEP + 10)
        self.screen.set_clip(clip)
        selected_rect = None
        for i, game in enumerate(games):
            row, col = divmod(i, COLS)
            y = GRID_TOP + (row - self.row_scroll) * ROW_STEP
            if y < GRID_TOP - ROW_STEP or y > GRID_TOP + ROWS_VISIBLE * ROW_STEP:
                continue
            x = GRID_LEFT + col * (TILE_W + GAP_X)
            rect = pygame.Rect(x, int(y), TILE_W, TILE_H)
            if i == sel:
                selected_rect = rect
                continue
            tile = self.card(game)
            self.screen.blit(tile, rect)
            self.draw_status_dot(game, rect, 5)
        if selected_rect:  # drawn last, a little larger, so it sits on top
            big = selected_rect.inflate(int(TILE_W * 0.08), int(TILE_H * 0.08))
            pygame.draw.rect(self.screen, TEXT, big.inflate(8, 8), 3, border_radius=14)
            self.screen.blit(self.card(games[sel], big.width, big.height), big)
            self.draw_status_dot(games[sel], big, 6)
        self.screen.set_clip(None)

        rows = math.ceil(len(games) / COLS)
        if rows > ROWS_VISIBLE:  # scroll bar
            track = pygame.Rect(W - 24, GRID_TOP, 4, ROWS_VISIBLE * ROW_STEP - GAP_Y)
            pygame.draw.rect(self.screen, (40, 44, 56), track, border_radius=2)
            thumb_h = track.height * ROWS_VISIBLE / rows
            thumb_y = track.top + (track.height - thumb_h) * self.row_scroll / (rows - ROWS_VISIBLE)
            pygame.draw.rect(self.screen, DIM, (track.left, int(thumb_y), 4, int(thumb_h)), border_radius=2)

    def draw_details(self, g: Game, sel: int, n: int):
        has_builds = len(self.versions(g)) > 1
        version = self.version_label(g)
        src = self.source_of(g)
        spring_pct = self.spring_of(g)
        elsewhere = self.multiplayer_anywhere(g)
        crt_on = self.crt_of(g)
        g = self.effective(g)
        x0 = GRID_LEFT
        y = GRID_TOP + ROWS_VISIBLE * ROW_STEP + 14
        pygame.draw.line(self.screen, (44, 48, 62), (x0, y - 8), (W - x0, y - 8))
        self.screen.blit(text(g.title, 32, TEXT, True), (x0, y))
        count = text(f"{sel + 1} / {n}", 18, FAINT)
        self.screen.blit(count, (W - x0 - count.get_width(), y + 12))
        y += 46
        emu = self.config.emulators.get(g.emulator, {}).get("name") if g.emulator else version
        if has_builds:
            emu = f"{emu if g.emulator else version}, change in Menu"
        sysname = self.system_by_id.get(g.system, {}).get("name", g.system)
        if crt_on:
            emu = f"{emu} · CRT filter"
        meta = text(" · ".join(str(p) for p in (g.year, sysname, emu if emu != sysname else None) if p), 20, DIM)
        self.screen.blit(meta, (x0, y))
        if g.ffb in FFB_LABELS:
            label, c = FFB_LABELS[g.ffb]
            if spring_kind(g):
                pct = f"{spring_pct}%" if self.springs_on else "off"
                label += f" · {pct}" if spring_kind(g) == "mame" else f" · spring {pct}"
            fx = x0 + meta.get_width() + 34
            pygame.draw.circle(self.screen, c, (fx, y + meta.get_height() // 2 + 1), 5)
            self.screen.blit(text(label, 20, c), (fx + 13, y))
        y += 30
        plan = self.plans.get(g.id)
        start = describe(self.input.bindings["select"][0])
        if plan and plan.ready:
            status, c = f"Ready: press {start} to race", GREEN
        elif plan and src and not src.only_if_installed and not updater.is_installed(src, APP_DIR):
            menu = describe(self.input.bindings["back"][0])
            status, c = f"Not installed: Menu ({menu}) > Install {src.name}", AMBER
        elif plan and plan.missing:
            status, c = plan.problem, RED
        elif plan and plan.url:
            status, c = f"Not installed yet: press {start} to open its project page", AMBER
        else:
            status, c = (plan.problem if plan else "?"), RED
        self.screen.blit(text(wrap(status, 19, W - 2 * x0)[0], 19, c), (x0, y))
        y += 26
        # The lines under the status share what room is left; when they don't all fit, the least needed go.
        lines = [(0 if c != DIM else 3, line, c) for line, c in self.rom_lines(plan, start)]  # (rank, text, colour)
        mp = multiplayer_of(g, self.config.emulators)
        if mp:
            words = " · ".join(f"{t.capitalize()}: {mp[t]}" for t in multiplayer_tags(mp))
            lines.append((4, "Multiplayer · " + words, BLUE))
        elif elsewhere:
            names = ", ".join(label for label, _ in elsewhere)
            lines.append((4, f"Multiplayer in {names} (Menu > Version)", DIM))
        if g.note:
            lines.append((5, g.note, FAINT))
        short = self.config.emulators.get(g.emulator, {}).get("caution_short") if g.emulator else None
        if short:
            lines.append((2, short, AMBER))
        if src and src.id in self.available:
            r = self.available[src.id]
            lines.append((1, f"Update available: {r.old_tag or '?'} > {r.new_tag}. Menu > Update {src.name}", AMBER))
        room = max(0, (H - 46 - y) // 24)
        keep = sorted(range(len(lines)), key=lambda i: (lines[i][0], i))[:room]
        for i in sorted(keep):
            _, line, c = lines[i]
            self.screen.blit(text(wrap(line, 17, W - 2 * x0)[0], 17, c), (x0, y))
            y += 24

    def draw_status_dot(self, game: Game, rect: pygame.Rect, r: int):
        plan = self.plans.get(game.id)
        if plan:
            pygame.draw.circle(self.screen, (0, 0, 0), (rect.right - 13, rect.top + 13), r + 2)
            pygame.draw.circle(self.screen, self.status_color(plan), (rect.right - 13, rect.top + 13), r)
        self.draw_multiplayer_tags(game, rect, r)

    def draw_multiplayer_tags(self, game: Game, rect: pygame.Rect, r: int):
        """ONLINE / LOCAL in the card's bottom right corner: filled for the version that will start, outlined when
        only another version has it (Menu > Version)."""
        tags = multiplayer_tags(self.multiplayer(game))
        solid = bool(tags)
        if not solid:
            tags = [t for t in ("online", "local") if any(mp.get(t) for _, mp in self.multiplayer_anywhere(game))]
        size = max(11, int(r * 2.3))
        x = rect.right - 10
        for tag in reversed(tags):
            label = text(tag.upper(), size, TEXT if solid else mix(TEXT, MULTI_COLORS[tag], 0.35), True)
            pill = pygame.Rect(0, 0, label.get_width() + size, label.get_height() + 2)
            pill.bottomright = (x, rect.bottom - 9)
            if solid:
                pygame.draw.rect(self.screen, MULTI_COLORS[tag], pill, border_radius=pill.height // 2)
            else:
                pygame.draw.rect(self.screen, (12, 14, 20), pill, border_radius=pill.height // 2)
                pygame.draw.rect(self.screen, MULTI_COLORS[tag], pill, 2, border_radius=pill.height // 2)
            self.screen.blit(label, label.get_rect(center=pill.center))
            x = pill.left - 5

    def hint_bar(self) -> str:
        b = self.input.bindings
        combo = " + ".join(describe(x) for x in b["exit_combo"])
        return (f"Steer / D-pad: browse   ·   {describe(b['prev_tab'][0])} / {describe(b['next_tab'][0])}: system   ·   "
                f"{describe(b['select'][0])}: start   ·   {describe(b['back'][0])}: menu   ·   hold {combo}: quit a game")

    def draw_overlay_panel(self, w: int, h: int) -> pygame.Rect:
        shade = pygame.Surface((W, H), pygame.SRCALPHA)
        shade.fill((0, 0, 0, 170))
        self.screen.blit(shade, (0, 0))
        rect = pygame.Rect(0, 0, w, h)
        rect.center = (W // 2, H // 2 - 10)
        pygame.draw.rect(self.screen, (24, 27, 36), rect, border_radius=20)
        pygame.draw.rect(self.screen, (60, 66, 82), rect, 2, border_radius=20)
        return rect

    MENU_ROWS = 10

    def draw_menu(self):
        items = self.menu_items()
        self.menu_index = min(self.menu_index, len(items) - 1)
        rows = min(len(items), self.MENU_ROWS)
        if self.menu_index < self.menu_top:
            self.menu_top = self.menu_index
        elif self.menu_index >= self.menu_top + rows:
            self.menu_top = self.menu_index - rows + 1
        self.menu_top = max(0, min(self.menu_top, len(items) - rows))
        rect = self.draw_overlay_panel(760, 120 + 52 * rows)
        blit_center(self.screen, text("Menu", 30, TEXT, True), W // 2, rect.top + 28)
        y = rect.top + 86
        for i in range(self.menu_top, self.menu_top + rows):
            label = items[i][0]
            cur = i == self.menu_index
            if cur:
                pygame.draw.rect(self.screen, (52, 58, 76), (rect.left + 36, y - 5, rect.width - 72, 44), border_radius=12)
            blit_center(self.screen, text(label, 24, TEXT if cur else DIM, cur), W // 2, y + 1)
            y += 52
        if self.menu_top > 0:
            blit_center(self.screen, text("▲", 16, FAINT), W // 2, rect.top + 64)
        if self.menu_top + rows < len(items):
            blit_center(self.screen, text("▼", 16, FAINT), W // 2, rect.bottom - 26)
        if self.notice:
            self.draw_notice()

    def draw_notice(self):
        title, paras = self.notice
        width = 900
        lines = []
        for p in paras:
            lines += wrap(p, 20, width - 80) + [""]
        rect = self.draw_overlay_panel(width, 150 + 26 * len(lines))
        blit_center(self.screen, text(title, 26, AMBER, True), W // 2, rect.top + 28)
        y = rect.top + 76
        for line in lines:
            self.screen.blit(text(line, 20, TEXT), (rect.left + 40, y))
            y += 26
        ok = describe(self.input.bindings["select"][0])
        blit_center(self.screen, text(f"{ok}: OK", 18, DIM), W // 2, rect.bottom - 38)

    def draw_learn(self):
        L = self.learner
        rect = self.draw_overlay_panel(860, 420)
        key, prompt, sub = L.current if not L.done else ("", "", "")
        blit_center(self.screen, text(f"Wheel setup · step {L.step + 1} of {len(LEARN_STEPS)}", 22, DIM),
                    W // 2, rect.top + 34)
        if L.phase == "release":
            blit_center(self.screen, text(f"Got it: {L.last_capture}", 36, GREEN, True), W // 2, rect.top + 120)
            blit_center(self.screen, text("Now let go.", 22, DIM), W // 2, rect.top + 176)
        else:
            blit_center(self.screen, text(prompt, 34, TEXT, True), W // 2, rect.top + 110)
            blit_center(self.screen, text(sub, 22, DIM), W // 2, rect.top + 166)
            if key == "exit_combo" and L.held_max:
                held = " + ".join(f"Button {b + 1}" for _, _, b in sorted(L.held_max))
                blit_center(self.screen, text(held, 26, AMBER, True), W // 2, rect.top + 216)
            bar = pygame.Rect(rect.left + 120, rect.top + 270, rect.width - 240, 8)
            pygame.draw.rect(self.screen, (48, 52, 66), bar, border_radius=4)
            fill = bar.copy()
            fill.width = int(bar.width * max(0.0, L.time_left) / L.TIMEOUT)
            pygame.draw.rect(self.screen, mix(DIM, TEXT, 0.4), fill, border_radius=4)
            blit_center(self.screen, text("Nothing pressed in time keeps the current control.", 18, FAINT),
                        W // 2, rect.top + 292)
        blit_center(self.screen, text("Keyboard: Enter skips a step · Esc cancels", 18, FAINT), W // 2, rect.bottom - 44)

    def draw_running(self):
        self.screen.fill(BG)
        if self.capture:
            c = self.capture
            title = c["game"].title if c["game"] else ""
            if c["stopped"]:
                head, line = "Stopping the capture", f"Closing {title}" if c["proc"] else ""
            elif c["phase"] == "gap" and c["queue"]:
                head = f"Capturing title screens: {c['tried']} of {c['total']} done"
                line = f"Next: {c['queue'][0].title} in {max(1, math.ceil(c['gap']))} s"
            elif c["phase"] == "closing":
                head, line = f"Capturing title screens: {c['tried']} of {c['total']}", f"Closing {title}"
            else:
                head = f"Capturing title screens: {c['tried']} of {c['total']}"
                line = f"{title}: waiting for its title screen"
            blit_center(self.screen, text(head, 34, TEXT, True), W // 2, 270)
            if line:
                blit_center(self.screen, text(line, 24, DIM), W // 2, 322)
            if not c["stopped"]:
                combo = " + ".join(describe(x) for x in self.input.bindings["exit_combo"])
                back = describe(self.input.bindings["back"][0]) if self.input.bindings.get("back") else "Menu"
                blit_center(self.screen, text(f"Press Esc or {back}, or hold {combo}, to stop", 22, AMBER),
                            W // 2, 372)
            return
        g = self.running_game
        blit_center(self.screen, text(f"Playing {g.title if g else ''}", 40, TEXT, True), W // 2, 280)
        combo = " + ".join(describe(x) for x in self.input.bindings["exit_combo"])
        blit_center(self.screen, text(f"Hold {combo} to quit the game, or quit it as usual", 24, DIM), W // 2, 340)
        if self.combo_held > 0:
            t = self.combo_held / float(self.config.settings.get("exit_hold_seconds", 1.5))
            pygame.draw.rect(self.screen, AMBER, (W // 2 - 200, 390, int(400 * min(1, t)), 8), border_radius=4)

    def draw(self, dt: float):
        if self.state in ("running", "capture"):
            self.draw_running()
        else:
            self.draw_browse(dt)
            blit_center(self.screen, text(self.hint_bar(), 17, FAINT), W // 2, H - 30)
            if self.state == "menu":
                self.draw_menu()
            elif self.state == "learn":
                self.draw_learn()
        busy = self.job if self.job and not self.job.finished else (
            self.updates if self.updates and not self.updates.done else None)
        if busy and self.state not in ("running", "capture"):
            with busy.lock:
                msg, frac = busy.message, busy.fraction
            if frac is not None:
                msg += f"  {int(frac * 100)}%"
            surf = text(msg + "…", 15, AMBER if busy.installing else FAINT)
            self.screen.blit(surf, (W - surf.get_width() - 16, 4))
        elif self.available and self.state == "browse":
            n = len(self.available)
            surf = text(f"{n} update{'s' if n > 1 else ''} ready to install: Menu", 15, AMBER)
            self.screen.blit(surf, (W - surf.get_width() - 16, 4))
        if self.toast_time > 0 and self.toast_msg:
            surf = text(self.toast_msg, 20, TEXT)
            box = surf.get_rect(center=(W // 2, H - 84)).inflate(36, 18)
            pygame.draw.rect(self.screen, (40, 44, 58), box, border_radius=12)
            self.screen.blit(surf, surf.get_rect(center=box.center))

    def run(self):
        while self.alive:
            dt = self.clock.tick(30 if self.state == "running" else 60) / 1000.0
            for ev in pygame.event.get():
                self.handle_event(ev)
            self.update(dt)
            self.draw(dt)
            pygame.display.flip()


# ---------------------------------------------------------------------------


def print_list():
    cfg = load_config()
    for g in cfg.games:
        p = plan_launch(g, cfg.emulators)
        state = "READY" if p.ready else ("LINK " if p.url and not p.missing else "MISSING")
        detail = subprocess.list2cmdline(p.cmd) if p.ready else p.problem
        print(f"{state:8} {g.system:12} {g.title:40} {detail}")
        for vid, label, alt in game_versions(g, cfg.emulators)[1:]:  # what the Menu can switch it to
            a = plan_launch(alt, cfg.emulators)
            what = subprocess.list2cmdline(a.cmd) if a.ready else a.problem
            mark = " (default)" if vid == g.default else ""
            print(f"{'':8} {'':12} {('  or ' + label + mark)[:40]:40} {what}")


def screenshots(out_dir: Path):
    """Render each screen to PNG without a window, to check the layout."""
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    pygame.init()
    app = App(headless=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    def shot(name, frames=40):
        for _ in range(frames):
            app.update(1 / 60)
            app.draw(1 / 60)
        pygame.image.save(app.screen, str(out_dir / f"{name}.png"))

    shot("browse_all")
    app.browse_action("next_tab")
    app.browse_action("next_tab")
    app.browse_action("right")
    app.browse_action("right")
    shot("browse_model3")
    app.browse_action("prev_tab")
    app.browse_action("prev_tab")
    for _ in range(3):
        app.browse_action("down")
    app.browse_action("right")
    shot("browse_all_scrolled")
    app.toggle_view()
    shot("carousel")
    app.toggle_view()
    app.state = "menu"
    app.menu_index = 1
    shot("menu", 2)
    app.state = "browse"
    app.start_learn()
    shot("learn", 2)
    app.finish_learn(cancelled=True)
    app.toast_time = 0
    app.running_game = app.current_game()
    app.state = "running"
    app.combo_held = 0.8
    app.draw(1 / 60)
    pygame.image.save(app.screen, str(out_dir / "running.png"))
    pygame.quit()
    print(f"Saved screenshots to {out_dir}")


def report_crash():
    msg = traceback.format_exc()
    try:
        LOG_PATH.write_text(msg, encoding="utf-8")
    except OSError:
        pass
    if os.name == "nt" and (sys.stderr is None or "pythonw" in Path(sys.executable).name.lower()):
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, msg[-1500:], "Wheel Launcher stopped", 0x10)
    else:
        print(msg, file=sys.stderr)


def main(argv=None):
    ap = argparse.ArgumentParser(description="A fullscreen game launcher driven by a steering wheel.")
    ap.add_argument("--windowed", action="store_true", help="start in a window")
    ap.add_argument("--list", action="store_true", help="print each game's status and command line, then exit")
    ap.add_argument("--screenshots", metavar="DIR", help="render each screen to PNG files without a window, then exit")
    ap.add_argument("--fix-paths", action="store_true",
                    help="point every TeknoParrot profile at the games folder now (also done before each launch), then exit")
    ap.add_argument("--update", action="store_true",
                    help="check launcher.json's 'updates' now and install every new release, the ports' too, then exit")
    args = ap.parse_args(argv)
    if (args.list or args.fix_paths or args.update) and sys.stdout is None:  # the packaged exe has no console
        sys.stdout = open(APP_DIR / "launcher-output.txt", "w", encoding="utf-8")
    if args.update:
        def show(msg, frac=None):
            if frac is None:
                print(msg + "...", flush=True)
        for r in updater.run_updates(load_config(CONFIG_PATH).updates, APP_DIR, UPDATES_PATH, show, force=True):
            print(updater.describe(r))
        return
    if args.fix_paths:
        config = load_config(CONFIG_PATH)
        for g in config.games:
            plan = plan_launch(g, config.emulators)
            for change in prepare_launch(plan):
                print(f"{g.id}: {change}")
        return
    if args.list:
        print_list()
        return
    if args.screenshots:
        screenshots(Path(args.screenshots))
        return
    pygame.init()
    app = None
    try:
        app = App(windowed=args.windowed)
        app.run()
    finally:
        pygame.quit()
        if app and app.updates and app.updates.installing:
            app.updates.wait()  # never leave a folder half updated
        if app and app.job and app.job.installing:
            app.job.wait()


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        report_crash()
        sys.exit(1)
