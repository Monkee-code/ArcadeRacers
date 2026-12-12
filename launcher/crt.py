"""The CRT filter: CRT Royale (a ReShade effect) for games made for tube monitors.

ReShade draws inside the game, so it adds no frame of delay. Its DLL has to sit beside the game's exe while the game
runs: put_in() copies it there and take_out() removes it again. Everything else (the DLLs, the shader, the settings
written for each game, the compiled shaders) stays in the launcher's CRT folder. ReShade gets two switches: it may not
touch controller input (so the wheel and its force feedback work as without it), nor the network.

A game says in launcher.json how its monitor worked: "crt": {"lines": 384, "columns": 496}, and its emulator or port
how ReShade gets in: "dll": "opengl32", "dxgi", "d3d9" or "vulkan" ("vulkan" needs no file beside the game).
"""

from __future__ import annotations

import filecmp
import hashlib
import json
import os
import shutil
import struct
import sys
import urllib.request
import zipfile
from pathlib import Path

SHADER = "crt-royale.fx"
DLLS = ("opengl32", "dxgi", "d3d9", "d3d11", "d3d12")
LAYER = "VK_LAYER_reshade"

# Fixed versions, so what is installed is what was tested. Each file must have the fingerprint (SHA-256) given here.
_ROYALE = "7ca7f7cbb7e7d016ca1756d0855879c3b7d0cc05"
_SHADERS = "fd0022170615ce0d8162d219bff07232fa6dd84f"
RESHADE = ("https://reshade.me/downloads/ReShade_Setup_6.8.0.exe",
           "207aea16205fbf952bc8fe1879966672454cf04002e7ad34237c7990a5b3c0b4")
HEADER = f"https://raw.githubusercontent.com/crosire/reshade-shaders/{_SHADERS}/Shaders/ReShade.fxh"
ROYALE = f"https://codeload.github.com/akgunter/crt-royale-reshade/zip/{_ROYALE}"


class CrtError(Exception):
    pass


def missing(folder: Path) -> list:
    """What the CRT folder still lacks, in words."""
    out = []
    if not (folder / "ReShade64.dll").is_file() or not (folder / "ReShade32.dll").is_file():
        out.append("ReShade")
    if not (folder / "Shaders" / SHADER).is_file() or not (folder / "Shaders" / "ReShade.fxh").is_file():
        out.append("CRT Royale")
    return out


def installed(folder: Path) -> bool:
    return not missing(folder)


def unpack_reshade(setup: Path, folder: Path) -> None:
    """ReShade's setup program carries its DLLs as a zip; only those are taken, the program itself is never run."""
    folder.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(setup) as z:
            for name in ("ReShade64.dll", "ReShade32.dll"):
                data = z.read(name)
                if data[:2] != b"MZ":
                    raise CrtError(f"{name} in {setup.name} isn't a DLL")
                (folder / name).write_bytes(data)
    except (zipfile.BadZipFile, KeyError) as e:
        raise CrtError(f"{setup.name} isn't a ReShade setup program ({e})")


def unpack_shader(archive: Path, folder: Path) -> None:
    """CRT Royale from a zip of its repository: the files under reshade-shaders/Shaders."""
    n = 0
    with zipfile.ZipFile(archive) as z:
        for i in z.infolist():
            rel = i.filename.partition("reshade-shaders/Shaders/")[2]
            if i.filename.upper().endswith("/LICENSE.TXT"):
                (folder / "Shaders").mkdir(parents=True, exist_ok=True)
                (folder / "Shaders" / "CRT-Royale-LICENSE.txt").write_bytes(z.read(i))
            if i.is_dir() or not rel or ".." in Path(rel).parts or Path(rel).is_absolute():
                continue
            out = folder / "Shaders" / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(z.read(i))
            n += 1
    if not n or not (folder / "Shaders" / SHADER).is_file():
        raise CrtError(f"{archive.name} has no CRT Royale in it")


def _fetch(url: str, out: Path, sha256: str | None = None) -> Path:
    req = urllib.request.Request(url, headers={"User-Agent": "ArcadeRacers"})
    with urllib.request.urlopen(req, timeout=30) as r, open(out, "wb") as f:
        shutil.copyfileobj(r, f)
    if sha256 and hashlib.sha256(out.read_bytes()).hexdigest() != sha256:
        out.unlink()
        raise CrtError(f"{url.rsplit('/', 1)[-1]} isn't the file expected, so it was not used")
    return out


def install(folder: Path, status=lambda msg, frac=None: None, fetch=_fetch) -> str:
    """Gets ReShade and CRT Royale from their own sites into the CRT folder. Only run when you ask for it."""
    tmp = folder / "Download"
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        status("Downloading ReShade")
        unpack_reshade(fetch(RESHADE[0], tmp / "reshade.zip", RESHADE[1]), folder)
        status("Downloading CRT Royale")
        unpack_shader(fetch(ROYALE, tmp / "crt-royale.zip"), folder)
        header = fetch(HEADER, tmp / "ReShade.fxh")
        shutil.copyfile(header, folder / "Shaders" / "ReShade.fxh")
    except OSError as e:
        raise CrtError(f"couldn't download the CRT filter: {e}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return "CRT filter installed"


def screen_size() -> tuple:
    """The main screen's real size in pixels, whatever Windows' display scaling."""
    if sys.platform == "win32":
        import ctypes
        mode = ctypes.create_string_buffer(220)  # DEVMODEW: dmSize at 68, dmPelsWidth and dmPelsHeight at 172
        struct.pack_into("<H", mode, 68, 220)
        if ctypes.windll.user32.EnumDisplaySettingsW(None, -1, mode):
            w, h = struct.unpack_from("<II", mode, 172)
            if w and h:
                return w, h
    return 1920, 1080


def is_64bit(exe: Path) -> bool:
    with open(exe, "rb") as f:
        if f.read(2) != b"MZ":
            raise CrtError(f"{exe.name} isn't a program ReShade can work in")
        f.seek(60)
        f.seek(struct.unpack("<I", f.read(4))[0])
        head = f.read(6)
    return struct.unpack("<H", head[4:6])[0] == 0x8664


def shape(spec: dict, width: int, height: int) -> dict:
    """The shader's values for a monitor with spec's lines and columns, drawn on a width x height screen."""
    lines = max(100, int(spec.get("lines", 480)))
    line = max(2, round(height / lines))  # whole pixels: uneven scanlines look worse than a few too many or too few
    triad = 3 * max(1, round(height / 1440))  # a multiple of 3, one pixel (or more) each for red, green and blue
    columns = spec.get("columns")
    # Emulators draw finer detail than the monitor showed; soften it to about the original's, or it glitters
    soft = min(6, round(height * 4 / 3 / columns / 2)) if columns else 0
    if spec.get("soft") is not None:  # an emulator that already draws the game at its own size
        soft = int(spec["soft"])
    return {
        "scanline_thickness": line, "mask_type": 1, "mask_triad_width": triad,  # slot mask, as arcade monitors had
        "crt_gamma": 2.2, "lcd_gamma": 2.2, "levels_contrast": 0.85,  # measured: closest to the game's own colours
        "preblur_effect_radius": f"{soft},{soft}", "preblur_sampling_radius": f"{soft},{soft}",
        "border_size": 0, "geom_mode_runtime": 0,
        **{k: v for k, v in (spec.get("shader") or {}).items()},
    }


def write_settings(folder: Path, name: str, spec: dict, width: int, height: int) -> Path:
    """Writes ReShade's settings for one game and returns the folder they are in."""
    base = folder / "Games" / name
    cache = folder / "Cache"
    base.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    preset = [f"Techniques=CRT_Royale@{SHADER}", f"TechniqueSorting=CRT_Royale@{SHADER}", "", f"[{SHADER}]"]
    preset += [f"{k}={v}" for k, v in shape(spec, width, height).items()]
    (base / "crt.ini").write_text("\n".join(preset) + "\n", encoding="utf-8")
    ini = ["[GENERAL]", f"EffectSearchPaths={folder / 'Shaders'}", f"TextureSearchPaths={folder / 'Shaders'}",
           f"IntermediateCachePath={cache}", f"PresetPath={base / 'crt.ini'}", "PerformanceMode=1",
           "SkipLoadingDisabledEffects=1", "", "[OVERLAY]", "TutorialProgress=4", ""]
    (base / "ReShade.ini").write_text("\n".join(ini), encoding="utf-8")
    return base


def _ours(path: Path, folder: Path) -> bool:
    """Whether the file beside a game is a copy of our ReShade, and not something else of the same name."""
    return any(src.is_file() and filecmp.cmp(path, src, shallow=False)
               for src in (folder / "ReShade64.dll", folder / "ReShade32.dll"))


def _noted(folder: Path) -> list:
    """The DLLs put beside games and not yet taken out (kept in a file, in case the launcher is closed meanwhile)."""
    try:
        return [Path(x) for x in (folder / "in-use.txt").read_text(encoding="utf-8").splitlines() if x]
    except OSError:
        return []


def _note(folder: Path, paths: list) -> None:
    f = folder / "in-use.txt"
    if paths:
        f.write_text("\n".join(map(str, dict.fromkeys(paths))) + "\n", encoding="utf-8")
    elif f.exists():
        f.unlink()


def put_in(folder: Path, name: str, exe: Path, spec: dict, width: int, height: int) -> dict:
    """Readies the filter for one start of exe. Returns the environment variables the game needs."""
    lack = missing(folder)
    if lack:
        raise CrtError(f"{' and '.join(lack)} not installed")
    dll = spec.get("dll")
    bits = spec.get("bits") or (64 if is_64bit(exe) else 32)  # "bits": for a 32-bit starter of a 64-bit game
    base = write_settings(folder, name, spec, width, height)
    env = {"RESHADE_BASE_PATH_OVERRIDE": str(base), "RESHADE_DISABLE_INPUT_HOOK": "1",
           "RESHADE_DISABLE_NETWORK_HOOK": "1"}
    if dll == "vulkan":
        layers = folder / "Vulkan" / str(bits)
        layers.mkdir(parents=True, exist_ok=True)
        (layers / "ReShade.json").write_text(json.dumps({
            "file_format_version": "1.0.0",
            "layer": {"name": LAYER, "type": "GLOBAL", "library_path": str(folder / f"ReShade{bits}.dll"),
                      "api_version": "1.3.268", "implementation_version": "1", "description": "ReShade",
                      "device_extensions": [{"name": "VK_EXT_tooling_info", "spec_version": "1",
                                             "entrypoints": ["vkGetPhysicalDeviceToolPropertiesEXT"]}]}},
            indent=2), encoding="utf-8")
        env["VK_ADD_LAYER_PATH"] = str(layers)
        env["VK_INSTANCE_LAYERS"] = ";".join(filter(None, [LAYER, os.environ.get("VK_INSTANCE_LAYERS", "")]))
        return env
    if dll not in DLLS:
        raise CrtError("this version can't use the filter")
    src, out = folder / f"ReShade{bits}.dll", exe.parent / f"{dll}.dll"
    if out.exists() and not _ours(out, folder):
        raise CrtError(f"the game already has its own {out.name}")
    if not out.exists() or not filecmp.cmp(out, src, shallow=False):
        _note(folder, _noted(folder) + [out])  # first, so a copy can't be forgotten
        shutil.copyfile(src, out)
    return env


def take_out(folder: Path) -> bool:
    """Removes the DLLs put_in placed (only our own: another file of that name stays). False if one is still in use."""
    left = []
    for p in _noted(folder):
        try:
            if p.is_file() and _ours(p, folder):
                p.unlink()
        except OSError:
            left.append(p)
    if _noted(folder) != left:
        _note(folder, left)
    return not left
