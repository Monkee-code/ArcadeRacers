# Wheel Launcher

One fullscreen menu for all the arcade racers: the Model 2 and Model 3 games in Supermodel, the Naomi and Atomiswave
games in Flycast, the MAME racers, the TeknoParrot games, and the PC ports and recomps. You can use it without touching
the keyboard: steer to browse, use the paddles to change system, press a button to race, and hold two buttons to quit
the game back to the menu.

It has two views; switch between them in the menu (**View**). The launcher remembers the view, the system and the game
you were on.

- **Grid** (the default): 15 games on screen at once, scrolling by rows.
- **Carousel**: one big card in the middle, with its neighbours on each side.

![The grid view, with Ace Driver: Victory Lap selected](docs/screenshot.png)

![The carousel view](docs/screenshot-carousel.png)

## Start it

In the `ArcadeRacers` folder, double-click `ArcadeRacers.exe`. It needs nothing installed: Python and pygame-ce are
packed in its `_internal` folder. It opens fullscreen.

- `ArcadeRacers.exe --windowed` opens it in a window.
- `ArcadeRacers.exe --list` prints each game's status and the exact command it would run. Use this to check paths.
- `ArcadeRacers.exe --fix-paths` points TeknoParrot's profiles at `ROMs\teknoparrot` now (it's also done before
  each TeknoParrot game starts).
- `ArcadeRacers.exe --update` checks for and installs updates now, and prints what it did (see below).

From the source instead: `run.cmd` sets up Python and pygame-ce in a `.venv` folder (you need Python 3), then runs
`wheel_launcher.py`. To rebuild the exe, run `build.cmd`; `make_release.py`
makes the zip for a GitHub release.

## One portable folder

Everything lives in one folder, and every path in `launcher.json` is relative to it, so the folder works from any
drive letter or another PC:

```
ArcadeRacers\
  ArcadeRacers.exe, _internal\   the launcher
  launcher.json, art\             its settings and card pictures (bindings.json and state.json appear here too)
  Emulators\Supermodel, Flycast, MAME   portable emulators, each keeps its own settings and saves
  Emulators\Supermodel-FFB       antonioneves69's FFB build of Supermodel (pick it per game in the Menu)
  updates.json, Updates\backup\   the release each updated folder is on, and the files the last update replaced
  ROMs\model2, model3, naomi, atomiswave, mame, teknoparrot
  TeknoParrot\                    TeknoParrot with its UserProfiles
  PC\                             put PC ports here (paths in launcher.json)
  Docs\                           the plans, the MAME FFB patch, and this launcher's source
```

TeknoParrot itself stores full paths. The launcher corrects them just before a TeknoParrot game starts, so a moved
folder still works. On a new PC, TeknoParrot and the games may still need their usual runtimes (Visual C++,
DirectX).

## The controls

At the first start with a wheel plugged in, the launcher walks you through six steps. Press each control when it
asks. A step you don't answer within 12 seconds keeps its current control.

| Step | Suggested control |
| --- | --- |
| Turn the wheel left | Steers through the games one at a time (in the grid, along each row and on to the next). The further you turn, the faster it moves |
| Previous / next system | The paddle shifters |
| Start a game | A button, or press a pedal all the way |
| Menu / back | Any button |
| Quit a running game | Two buttons held together for 1.5 s. Pick two the games don't need |

The D-pad works too. Left and right move one game. Up and down move a row in the grid, and change system in the
carousel. Before setup, buttons 5 and 6 change system (the paddles on many wheels, such as the Logitech G29). To redo
the setup, open the menu and choose **Set up wheel**, or press F2. The choices are saved in `bindings.json`.

The keyboard works too. The arrow keys browse, Page Up/Down change system, Enter starts, Esc opens the menu and F11
switches fullscreen.

While a game runs, the launcher hides itself. It keeps reading the wheel only for the quit combo, and comes back when
the game closes, however it closes.

## Set up your games: launcher.json

Open `launcher.json` in a text editor and fix the paths. Then pick **Reload launcher.json** in the menu.

- **`emulators`**: `exe` is relative to the launcher's folder and `romdir` relative to the emulator's folder, unless you
  give a full path. `teknoparrot_games` is the folder TeknoParrot's game paths are pointed at.
- **Each game** has `rom` (the MAME-style set name, e.g. `scud`), `emulator`, and `ffb`, which is the FFB status
  shown on screen. A game can have its own `exe`, `args` or `cwd` in place of its emulator's.
- **In `args`**: `{rom}` is the set name, `{rom_file}` is its zip in `romdir`, and `{romdir}`, `{exe_dir}` and
  `{launcher_dir}` are folders.
- **TeknoParrot games**: set `rom` to the profile's file name in TeknoParrot's `UserProfiles` folder. The launcher
  runs `TeknoParrotUi.exe --profile=<that file>`. The file names in the list are guesses; check yours.
- **A port that isn't installed yet**, such as Project R's Rush or the Daytona USA 2 port, opens its project page in
  your browser when you start it.
- **To add a game**, copy an entry and give it a new `id`. To add a system, add it under `systems` with a colour.

The dot on each card shows the game's status. Green means ready. Amber means not installed, with a project page to
open. Red means something is missing, and the text under the card says what.

### Artwork

Put a picture named after the game's `id` in `art/`, for example `art/scud.png` or `art/daytona.jpg`. It fills the
card. Without one, the Menu can make it:

- **Download pictures (libretro)** fetches each game's title screen (or a snap, or the flyer) from the
  [libretro thumbnails](https://github.com/libretro-thumbnails) into `art/libretro/`. The names are each game's
  `libretro` list in `launcher.json`. 20 of the games are there; the Model 3, TeknoParrot and port-only games are not.
- **Capture this game's title screen** and **Capture missing title screens** start the games one by one, wait for
  the title screen (`capture_seconds`, 30 by default, or a game's own `capture_after`), take a picture of its window
  into `art/captured/`, and close it. A black picture is retried twice, then skipped (see `launcher.log`).

**Stopping a capture:** press **Esc** (it works while a game is in front), press the Menu button, or hold the quit combo. Between games the launcher comes back for 3 seconds (`capture_gap_seconds`) and shows what's next. A game whose window stops answering is closed after 20 seconds and the run goes on, so one stuck game can't hang the launcher.

A card uses your own picture first, then a captured one, then a libretro one. A game with none gets a card drawn in
its system's colour.

**Menu > Pictures** switches what every card shows: *best available* (the order above), *titles only* (the coloured title cards), *downloaded art* (libretro) or *title screens* (your captures). A game with no picture of that kind shows its title card. The choice is saved; `settings.pictures` in `launcher.json` sets the first one (`best`, `titles`, `downloaded` or `captured`).

## Versions: emulators and ports

Many games can be played more than one way: on an emulator, on an emulator build, or as a PC port. Select the game,
open the Menu and choose **Version** to go through them. A game's `default` in `launcher.json` says which one it starts on. The details line says which one is in use. The choice is kept
in `state.json`. `ArcadeRacers.exe --list` shows every version's command.

| Game | Versions |
|---|---|
| Daytona USA | Supermodel, Supermodel FFB build, alphanu1's recomp, reModel |
| Sega Rally Championship | Supermodel, FFB build, wanszai's port, LaurentGarcia's recomp, reModel |
| STCC, Indy 500, Over Rev | Supermodel, FFB build, reModel |
| Daytona USA 2 Power Edition | Supermodel, FFB build, wanszai's port |
| Scud Race | Supermodel, FFB build, wanszai's port |
| Sega Rally 2 | Supermodel, FFB build, Sega Rally 2 Native (built by NicoLauncher) |
| Emergency Call Ambulance | Supermodel, FFB build, thefixinhixon's recomp |
| Ridge Racer | MAME FFB build, wanszai's Ridge Racer Collection |
| Rave Racer | MAME FFB build, Ridge Racer Collection, namco22-decompile |
| Ace Driver | MAME FFB build, namco22-decompile |
| Dirt Dash | namco22-decompile, MAME FFB build |
| Cruis'n USA | MAME FFB build, MidV Recomp |
| Mario Kart Arcade GP 2 | OpenGP (the default), TeknoParrot |
| Wangan Midnight MT 3DX+ | TeknoParrot, Super3DX+ |
| Ridge Racer 2 | Ridge Racer Collection, namco22-decompile, MAME FFB build (PC tab) |
| Virtua Racing, Motocross Go!, Crazy Taxi 3 | ports (PC tab) |
| Initial D Arcade Stage 3 | Reimagined, a fan rebuild on your disc (PC tab) |
| San Francisco Rush: The Rock, Rush 2049 | ProjectR (PC tab) |
| OutRun 2006 | rea's OutRun launcher, your game folder with C2C Multi Input (PC tab) |
| Slip Stream | the full MAME (no force feedback) |
| Crazy Taxi | Flycast (the Naomi arcade original) |
| F-Zero AX | TeknoParrot (no force feedback: see Notes) |

A version that isn't installed says so on the details line. If the launcher can install it, the Menu has an
**Install** button. **Open its project page** opens the GitHub page of the version in use, for questions and issues.

reModel has no wheel force feedback yet (pad rumble only), so Supermodel stays the default for the Model 2 games.

### ROM files each port needs

The ports don't use the emulators' ROM folders: each wants its own files in its own folder. Each version's
`roms` in `launcher.json` lists them as its project's page does, with paths from the port's exe (`"a|b"` when
either will do, `"optional": true` for ones that only add something). When one is missing, the details say which
file, what it is and where it goes (for example *Missing namcoc74.zip: put it in PC/namco22-decompile/roms*), and
Start opens the project page. Optional ones that aren't there get a quiet line (*daytona2.zip (adds a track)*).
Ports that take your files in their own setup (Sega Rally 2, Super3DX+, OpenGP, ProjectR, OutRun 2006) say what
it will ask for when they aren't installed yet.

| Port | Files |
|---|---|
| Sega Rally (wanszai) | `srallyc.zip` beside the exe |
| Daytona USA 2 (wanszai) | `dayto2pe.zip`; optional `daytona2.zip`, `scud.zip` (a track each) |
| Scud Race (wanszai) | `scud.zip`; optional `dayto2pe.zip` (the Hornet) |
| Virtua Racing (wanszai) | `roms/vr.zip` |
| Ridge Racer Collection | `roms/`: `ridgerac`, `ridgeracb`, `ridgera2`, `raverace`, `namcoc71`, `namcoc74` (.zip) |
| namco22-decompile | `roms/`: the game's zip, plus `namcoc74.zip` for Ace Driver, Rave Racer and Ridge Racer 2; Dirt Dash also `dirtdasha.zip` |
| Daytona USA recomp | `roms/daytona.zip` in its project folder |
| Emergency Call Ambulance | `ROMs/eca.zip` |
| Cruis'n USA (MidV) | `crusnusa.zip` beside the exe |
| Initial D 3 Reimagined | `rom/`: the disc (`gds-0032c.chd` or `gds-0033.chd`) and its key (`initdv3j.zip` / `317-0379-jpn.pic`, or `initdv3e.zip` / `317-0384-com.pic`) |

## Multiplayer

![The Multiplayer tab](docs/screenshot-multiplayer.png)

Cards show **ONLINE** (over the internet) and **LOCAL** (on one screen, or linked over a LAN) tags: filled when
the version that starts has it, outlined when only another version does (Menu > Version switches). The details
line says how, and the **Multiplayer** tab lists every game with it in some version. Each version's
`multiplayer` in `launcher.json` comes from its project's own documentation; TeknoParrot games are read from
TeknoParrot's profiles (TeknoParrot Online), so new ones need no entry.

| Game | Online | Local |
|---|---|---|
| Sega Rally Championship | wanszai port, up to 8 | wanszai port: 2-player split screen, LAN; reModel: split screen, LAN |
| Daytona USA, STCC, Indy 500, Over Rev | | reModel: 2-player split screen version, LAN link; Daytona recomp: LAN link (experimental) |
| Daytona USA 2, Scud Race | wanszai ports | wanszai ports: LAN link |
| Rave Racer, Ridge Racer 2 | Ridge Racer Collection, namco22 (Rave Racer), up to 8 | |
| Virtua Racing | wanszai port, up to 8 (experimental) | system link over LAN |
| OutRun 2006 | community server | LAN |
| Mario Kart Arcade GP 2 | | OpenGP: linked cabinets over LAN, up to 4 |
| Maximum Tune 3DX+ | Super3DX+ versus | Super3DX+ LAN versus |
| Initial D Arcade Stage 3 | Reimagined: battles | |
| Initial D 6 AA, Sega Rally 3, Maximum Tune 6RR | TeknoParrot Online | |

Not marked: MidV Recomp's link play (its network part isn't done yet), and linking two Supermodel copies.

## Mods

A port can have optional add-ons, each a folder of its own: Initial D 3 Reimagined's extra courses in `Mods\Maps`.
The launcher looks for them in the port's latest GitHub release (the `Initial-D-Track-*.zip` files) and on
GameBanana (every mod of the game), after its update checks. The Menu then offers **Install N new mods** and
**Update N mods**, and shows how many are installed. A course from both places is the release's copy. A pack
counts as changed when the release's SHA256SUMS.txt gives it a new checksum, or GameBanana a new file. The
first check reads each GameBanana zip's list of files once (about a minute); later checks take a few seconds.
What was installed is kept in `updates.json` under `mods:<source id>`.

## Centring spring

Games with no force feedback at all (Crazy Taxi, Crazy Taxi 3, Slip Stream, F-Zero AX, the reModel versions, the
namco22 Ridge Racer 2) get a centring spring, like the arcade cabinets' physical one. The launcher holds it on the
wheel while the game runs and lets go when it ends. It starts 10 s after the game (`settings.spring_delay_seconds`):
a game that takes the wheel's force feedback for itself gets it first, and the spring then gives way (see
launcher.log). Crazy Taxi 3 (PC) is such a game: it sends one effect of its own, a shake, and no centring. For the FFB MAME build's spring-only games (Ridge Racer, Rave
Racer, and the MAME versions of Dirt Dash and Ridge Racer 2), MAME makes the spring and the launcher tells it how strong.

Each game keeps its own strength: in the Menu, **Centring spring: N%** goes up 10% each time you choose it (after
100% it goes to off). While that row is highlighted you feel the spring on the wheel. Your choices are saved in
`state.json`. A game's starting value is its `spring` in `launcher.json` (Crazy Taxi and Crazy Taxi 3 35%, Slip Stream
50%, as guesses); the others start at `settings.spring_default` (40%), and the MAME games at 48%, what they had before.
**Centring springs** in the Menu turns them all off (and back on): then the launcher never touches the wheel and
MAME adds no spring, for when your wheel's own software makes the spring. `settings.springs` is where it starts.

On a VRS DirectForce Pro, set Spring in the VRS software to let the game's effect through ("Game" or both), not
"Device Effect Only": the launcher's spring, like MAME's and Supermodel's, is a game effect. Keep the VRS's own
Spring at 0 while the launcher's are on, or the two add up.

`settings.spring_device` can name the wheel (part of its name) if more than one device can do force feedback.

## CRT filter

Most of these games were made for tube monitors. **Menu > CRT filter for all tube-era games** gives them that picture
back: scanlines, the slot mask arcade monitors had, and their slight glow. **CRT filter: on/off**, on a game, sets that
game alone. It's off until you turn it on, and not offered for games made for flat panels.

It is [CRT Royale](https://github.com/akgunter/crt-royale-reshade) in [ReShade](https://reshade.me), which draws inside
the game, so it adds no frame of delay. **Menu > Install the CRT filter** gets both from their own sites (about 4 MB)
into the `CRT` folder; nothing is downloaded before you choose that.

- **Faithful to each game.** The scanlines follow the original monitor: 384 lines for Model 2, Model 3 and Virtua
  Racing, 480 for System 22 and Naomi, 400 for Cruis'n, 216 for Cisco Heat. Detail finer than the monitor could show is
  softened to the original's. The values were chosen by measuring on Sega Rally: colours stay within about 2% of the game's.
- **Your wheel isn't involved.** ReShade is started with its input part switched off, so force feedback and controls are
  the game's own. That also means ReShade's own menu doesn't open in the game.
- **Nothing stays behind.** Its DLL sits beside the game only while it runs (Vulkan games don't need it at all), and a
  file the game already had is never replaced. If the filter can't go in, the game starts without it and
  `launcher.log` says why.
- **It needs pixels:** 1440p or 4K look best. At 1080p a 480-line game gets 540 thin lines. With the filter on,
  Supermodel is started at your screen's own resolution, and MAME uses its OpenGL output.
- **Where it doesn't work:** Crazy Taxi 3 (it closes), the TeknoParrot games, reModel, the Sega Rally recomp, and
  OutRun 2006 through its launcher (its Multi Input version works).

The values are in `launcher.json`: see `_crt_help` there. To change the look, give a game `"shader"` in its `crt`, for
example `"crt": {"lines": 384, "columns": 496, "shader": {"mask_type": 0, "geom_mode_runtime": 1}}` for an aperture
grille and a curved screen.

## Updates

The launcher checks for updates in the background at startup. When GitHub confirms that an installed version is
current, the launcher reuses that result for six hours unless the version or release criteria change. Failed checks
and pending updates are checked again on the next start. `--update` bypasses the cache and installs updates.

- **Emulators update by themselves** (`"mode": "auto"`): the Supermodel FFB build and Flycast, once they're
  installed. Nothing is ever downloaded for the first time unless you pick **Install** in the Menu.
- **Ports ask first** (`"mode": "ask"`). A new release shows as "N updates ready to install" at the top right, and on
  the game's details line. The Menu then has **Update … to …** for the game, and **Install all updates**.
  `ArcadeRacers.exe --update` installs everything new at once.
- **Your settings stay.** Files under `keep` (ini files, NVRAM, saves, ROMs) are never overwritten.
  `Supermodel.ini` gets the new release's new settings added, with your values left as they are.
- **Nothing is left half done.** Each replaced file is first copied to `Updates\backup\<name>\<old version>`. If
  something fails part way, the files already changed are put back. Files a release no longer has are left in place.
- **No game starts while files are being replaced**, and closing the launcher waits for that to finish.
- **Offline is fine**: it just skips the check.

A port you installed yourself is matched to its release the first time: the launcher reads the checksum of the exe in
the releases published around the date of yours (without downloading them), and records that version in
`updates.json`.

| Name | GitHub | Folder | How |
|---|---|---|---|
| Supermodel FFB build | antonioneves69/Supermodel | `Emulators\Supermodel-FFB` | auto |
| Flycast | flyinghead/flycast | `Emulators\Flycast` | auto |
| Daytona USA 2 port | wanszai/DaytonaUSA2 | `PC\DaytonaUSA2` | ask |
| Scud Race port | wanszai/Scud-Race | `PC\ScudRace` | ask |
| Sega Rally port | wanszai/Sega-Rally-Championship-1995 | `PC\SegaRally` | ask |
| Ridge Racer Collection | wanszai/Ridge-Racer-Collection | `PC\Ridge Racer Collection` | ask |
| Virtua Racing port | wanszai/Virtua-Racing---XBOXONE-Windows | `PC\VirtuaRacing` | ask |
| OutRun 2006 launcher | akitaonrails/rea-outrun-2006 | `PC\OutRunLauncher` | ask |
| OutRun 2006 C2C Multi Input | hyp36rmax/multi-device-input | `PC\OutRun2006C2C` | ask, install by hand (needs your game) |
| OpenGP | OpenGP-dev/OpenGP | `PC\OpenGP-windows-x64` | ask |
| reModel | asdfgasfhsn/reModel | `Emulators\reModel` | ask (Install copies your Model 2 ROMs into its `rom` folder) |
| namco22-decompile | spacestate1/namco22-decompile | `PC\namco22-decompile` | ask (100 MB, every game at once) |
| ECA recomp | thefixinhixon/emergency-call-ambulance-recomp | `PC\eca` | ask |
| MidV Recomp | Endprodukt/midv-recomp | `PC\MidV Recomp` | ask |
| Super3DX+ | smolderyguest/Super3DXPlus | `PC\Super3DXPlus` | the commit its setup built vs GitHub; Update runs its `setup.bat` |
| ProjectR | t3hd0gg.com/project-r (not GitHub) | `PC\ProjectR` | the version on its page vs your README.txt; Update opens the page for the installer |
| Initial D 3 Reimagined | distilledorion-sketch/Initial-D-Arcade-Stage-3-Reimagined | `PC\\Initial-D-Arcade-Stage-3-Reimagined` | its `package-version.txt` vs the latest release; Update starts the game, whose own Update fetches only the changed files |
| Sega Rally 2 Native | snicolast/SegaRally2Native | `PC\NicoLauncher\projects\segarally2` | the commit NicoLauncher built vs GitHub; Update opens NicoLauncher |
| Daytona USA recomp | alphanu1/daytona-arcade-recomp | `PC\daytona-arcade-recomp` | new commits; Update runs `git pull` and its `setup.ps1` in a window of its own |

Sega Rally 2 Native and the Daytona recomp have no releases: they are built from source on your PC. NicoLauncher
builds Sega Rally 2 (press Update there). The Daytona recomp's `setup.ps1` installs what it needs to build (Visual
Studio Build Tools, CMake), so it runs only when you press Update. A fresh install of a wanszai port copies your ROM
zips in from `ROMs\`. MAME (this project's own build) and TeknoParrot (which updates itself) are not on the list.
To turn the check off, set `"check_updates": false` in `settings`.

## Supermodel: stock or the FFB build

Every Supermodel game runs on the official build unless you pick otherwise. To switch one, select it, open the
Menu and choose **Version**: *Stock*, *antonioneves69 FFB build*, then any port of that game. **Use … for all
Supermodel games** gives every Supermodel game the build the current game has. The choice is kept in `state.json`;
`ArcadeRacers.exe --list` shows both commands for each game.

On the FFB build, Sega Rally, Sega Rally 2 and Scud Race get its ENHANCED force feedback (their `builds` entry in
`launcher.json`). Sega Rally 2 uses ENHANCED PLUS. Each game's note says how to go back to the drive board alone. The
other nine games run on it with the drive board's own force, as on stock. Its effects are tuned in the game: press
Tab (keyboard), then the Force feedback page. Changes apply at once, and **Save for this game** keeps them. They are
also in `Emulators\Supermodel-FFB\Config\Supermodel.ini`.

The launcher shows the author's note when you pick the FFB build. In the author's words:

> Please bear in mind all of these require fucking around with values. Specially since some overwrite or downplay
> others in native. This is not for masses. Its for people who like fbb and get messy with it. Outside DD world im
> sure the exp will not be optimal on belt driven old stuff like g25s etc. Lots of these competing effects require
> lots of detail. A csw 2.5 may get away with it but not the plastic stuff. Or at least I dont expect it to.
>
> That said: they all give a lot of flavor to games. Even scud and sr1 who have great native ffb. You add colisions
> and landings and remove a simple thing like spring going away in a drift in scud from 75 to 0 in 1 frame and just
> that snap being gone feels a new game. And sr2 obviously benefits the most cause it never had ffb because a spring
> and rumble dont qualify as ffb honestly.

## Notes

- **Force feedback** comes from the emulators themselves (see `Docs\FFB-PLAN.md`); the launcher only starts them.
  Supermodel runs the official build by default. See "Supermodel: stock or the FFB build" below.
- If an emulator can't use your wheel's force feedback while the launcher is open, set
  `"release_wheel_while_playing": true` in `launcher.json`. The launcher then lets go of the wheel while a game runs,
  and the quit combo stops working, so quit the game the usual way.
- **TeknoParrot force feedback** is TeknoParrot's own (FFB Blaster, on in each game's TeknoParrot settings), so
  FFB Arcade Plugin isn't needed. Use the plugin for a game only if you want its per-game tuning, and turn that
  game's FFB Blaster off then, or both will drive the wheel.
- **F355 Challenge triple screen**: set it up in Flycast (Multiboard). The launcher starts the main board as usual.
- **F-Zero AX** runs through TeknoParrot (its Dolphin build): set the game up in TeknoParrot first. It has no force
  feedback anywhere yet. The cabinet's wheel is a servo the game tells where to turn, and Dolphin reads those commands
  but sends nothing to a PC wheel.
- **OutRun 2006** needs your own PC copy of the game. Run `PC\OutRunLauncher\OutRunLauncher.exe` once and point it at
  the game's folder; after that the launcher starts it straight away (`--no-window`). The game makes no force feedback
  of its own. C2C Multi Input adds some (HYP36Rforce), installed over your game in `PC\OutRun2006C2C`.
- **Slip Stream** runs on `Emulators\MAME-full` (a copy of the official MAME 0.289): the FFB build only has the
  four drivers it was patched for, and Slip Stream's driver (Sega System 32) sends no motor signal anyway.
- **Dirt Dash** (namco22-decompile) plays the DT2 Ver.A program, which MAME keeps in the `dirtdasha` clone. Its
  files are in `PC\namco22-decompile\roms\dirtdasha.zip`, made from your MAME 0.285 set; your dirtdash.zip is as it was.
  Dirt Dash and Ridge Racer 2 also have their own copies in `ROMs\mame` for the FFB MAME build.
- **Crazy Taxi** is the Naomi original on Flycast (`ROMs\naomi\crzytaxi.zip`, made from your MAME 0.285 set).
  **Crazy Taxi 3** is your PC version. TeknoParrot has a TeknoChi (Chihiro) profile for the arcade one, High Roller,
  but it is for Patreon supporters and needs the GD-ROM image (MAME's `crtaxihr` set has only its security chip).
  Xidi isn't used: it only talks to XInput controllers, and a DirectInput wheel gets the game's shake directly.
- **Super3DX+** is built from your TeknoParrot copy of Maximum Tune 3DX+ by its `setup.bat`; the launcher starts
  `super3dx.exe` under `PC\Super3DXPlus`. It checks the configured folder first, then looks for
  `Super3DXPlus-Japan`, `Super3DXPlus-JP` and `Super3DXPlus-Export`.
- **Mario Kart Arcade GP 2 (OpenGP)**: the first Play in OpenGP builds the game from your disc image, once per version.

## Tests

```
.venv\Scripts\python -m unittest test_launcher
```

The tests use fake devices to check the wheel setup, steering and pedal handling, the D-pad, grid and carousel
navigation, the quit combo and the launch commands.
