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
| [`launcher`](launcher) | The launcher (Python + pygame-ce): grid and carousel views, a game's other versions (emulators, ports, recomps), update checks and installs for the emulators and ports, add-on (mod) installs, title-screen capture, which games have online or local multiplayer (and in which version), a CRT filter (CRT Royale) matched to each game's original monitor, and a per-game centring spring for games with no force feedback. Its [README](launcher/README.md) covers it all. |
| [`mame-ffb`](mame-ffb) | A patch for MAME 0.289 that turns the drive-board output of several racers into wheel force feedback through SDL. |
| [`dolphin-ffb`](dolphin-ffb) | Work in progress: Triforce (F-Zero AX) servo commands as wheel force in Dolphin. |
| [`docs`](docs) | The force-feedback plan per game, drive-board ROM notes, and a VRS DirectForce Pro setup checklist. |

## Try it

1. Download `ArcadeRacers-...-win64.zip` from [Releases](https://github.com/Monkee-code/ArcadeRacers/releases) and
   unzip it where you can write (not Program Files). It's only the launcher, for 64-bit Windows 10 or 11; you don't
   need Python.
2. Run `ArcadeRacers.exe`. It isn't signed, so Windows may warn about an unknown publisher; the release page has the
   zip's SHA-256. With a wheel plugged in, it walks you through the controls; a keyboard works too.
3. Add your emulators and games to the folders that are already there. `START-HERE.txt` has an example, and each
   game's details line says what is missing and where it goes.

Start with your wheel's strength set low, above all on a direct-drive wheel.

## Run or build it from source

Run `launcher\run.cmd` (it sets up Python and pygame-ce on first start), or `launcher\build.cmd` to make
`ArcadeRacers.exe`. Every path in [`launcher/launcher.json`](launcher/launcher.json) is relative to the launcher's
folder; edit it to match your own layout.

Tests: `python -m unittest test_launcher` in `launcher`.

## Projects it uses

The launcher starts and updates these; they are separate projects with their own licences:
[Supermodel](https://github.com/trzy/Supermodel), [MAME](https://github.com/mamedev/mame),
[Flycast](https://github.com/flyinghead/flycast), [Dolphin](https://github.com/dolphin-emu/dolphin),
[TeknoParrot](https://teknoparrot.com), and the ports and recomps listed in `launcher.json` with their project
pages (Menu > Open its project page). The CRT filter is [CRT Royale](https://github.com/akgunter/crt-royale-reshade) in
[ReShade](https://reshade.me), installed from their own sites when you ask for it. Game pictures come from
[libretro-thumbnails](https://github.com/libretro-thumbnails/libretro-thumbnails) when you ask for them.

## Licence

[MIT](LICENSE), except the patches in `mame-ffb` and `dolphin-ffb`: they change MAME and Dolphin, so they are
under those projects' own licences (GPL-2.0-or-later). The download also contains Python, pygame-ce (LGPL), SDL and
other libraries; their licences are in [`launcher/licenses`](launcher/licenses).

This is a fan project, not affiliated with or endorsed by any of the game publishers.
