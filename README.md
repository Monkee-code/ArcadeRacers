# ArcadeRacers

![ArcadeRacers icon](launcher/icon/preview-sizes-night.png)

A wheel-driven launcher for arcade racing games on Windows, and the force-feedback work behind it: you browse,
start and quit every game with the wheel and pedals, and each game gets the best force feedback available for it.

![The grid view](launcher/docs/screenshot.png)

**No games are included.** This repository has no ROMs, disc images, BIOS files, game files, emulators or game
artwork. You supply your own copies of the games you own; the launcher only points at them.

## What's here

| Folder | What it is |
|---|---|
| [`launcher`](launcher) | The launcher (Python + pygame-ce): grid and carousel views, a game's other versions (emulators, ports, recomps), update checks and installs for the emulators and ports, add-on (mod) installs, title-screen capture, which games have online or local multiplayer (and in which version), and a per-game centring spring for games with no force feedback. Its [README](launcher/README.md) covers it all. |
| [`mame-ffb`](mame-ffb) | A patch for MAME 0.289 that turns the drive-board output of several racers into wheel force feedback through SDL. |
| [`dolphin-ffb`](dolphin-ffb) | Work in progress: Triforce (F-Zero AX) servo commands as wheel force in Dolphin. |
| [`docs`](docs) | The force-feedback plan per game, drive-board ROM notes, and a VRS DirectForce Pro setup checklist. |

## Using it

1. Put the launcher's files in a folder with your emulators, ROMs and ports, laid out as in
   [`launcher/launcher.json`](launcher/launcher.json) (every path there is relative to the launcher's folder), or edit
   `launcher.json` to match your own layout.
2. Run `launcher\run.cmd` (it sets up Python and pygame-ce on first start), or `launcher\build.cmd` to make
   `ArcadeRacers.exe`.
3. **Menu > Set up wheel** the first time.

Tests: `python -m unittest test_launcher` in `launcher`.

## Projects it uses

The launcher starts and updates these; they are separate projects with their own licences:
[Supermodel](https://github.com/trzy/Supermodel), [MAME](https://github.com/mamedev/mame),
[Flycast](https://github.com/flyinghead/flycast), [Dolphin](https://github.com/dolphin-emu/dolphin),
[TeknoParrot](https://teknoparrot.com), and the ports and recomps listed in `launcher.json` with their project
pages (Menu > Open its project page). Game pictures come from
[libretro-thumbnails](https://github.com/libretro-thumbnails/libretro-thumbnails) when you ask for them.

## Licence

[MIT](LICENSE), except the patches in `mame-ffb` and `dolphin-ffb`: they change MAME and Dolphin, so they are
under those projects' own licences (GPL-2.0-or-later).

This is a fan project, not affiliated with or endorsed by any of the game publishers.
