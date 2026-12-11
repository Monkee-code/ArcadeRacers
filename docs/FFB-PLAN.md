# Native force feedback for arcade racers without FFB Arcade Plugin

Findings as of 2026-12-11, from the source of each project on GitHub.

## Why not recompile like cps2recomp / spelunkomp

Those projects translate 2D boards' CPU code (68000, SH-3, Z80) to C++ and rewrite the boards' small 2D video and
sound chips. Every game on this list runs on a 3D board (Model 2/3, Naomi, Atomiswave, Namco System 22, Midway
V-Unit, Atari Seattle). On these boards the CPU is the easy part. The 3D hardware (TGP and Real3D, PowerVR2,
Namco's polygon chips) is the hard part, and an emulator already reimplements it. A recomp of one 3D board would
take years, and force feedback does not need one.

Force feedback needs only one thing. On the real cabinet the game sends commands to a **drive board**. Something
has to turn those commands into forces on a PC wheel. The plugin does this from outside the emulator, by reading
its memory or its output signals. The native fix is to do it inside the emulator.

## Where each game stands

| Game(s) | Board | Today | Native path |
| --- | --- | --- | --- |
| Daytona USA, Sega Rally, STCC, Indy 500, Over Rev | Model 2 | M2 Emulator (closed) + plugin memory hooks | **Already done upstream**: Supermodel now runs Model 2 (`daytona`, `srallyc`, `stcc`, `indy500`, `overrev` in `Config/Games.xml`). It emulates the Model 2 drive board's Z80 (`Src/Model2/Model2DriveBoard.cpp`) and sends it to SDL haptics. It is in Supermodel's Dec 2026 source, so you need a recent dev build |
| Daytona 2, Sega Rally 2, Scud Race/Plus, Le Mans 24, ECA, Dirt Devils | Model 3 | Supermodel | **Already native**: the drive board is emulated, with `ForceFeedback=1` through SDL haptics or DirectInput. The plugin is only needed for its per-game tuning |
| Ferrari F355 Challenge (triple screen) | Naomi | Flycast | **Already native**: `core/hw/naomi/midiffb.cpp` decodes F355's MIDI drive board into torque, spring and damper. Deluxe triple screen works through Flycast's multiboard support (`MultiboardSlaves`) |
| Maximum Speed, Faster Than Speed | Atomiswave | Demul (closed) + plugin | **Move to Flycast**: `core/hw/naomi/atomiswave.cpp` already turns the game's FFB register into torque |
| Ace Driver, Ace Driver VL | Namco System 22 | MAME + plugin | **Done**: `-output ffb` reads the game's torque word from RAM (below) |
| Ridge Racer, Rave Racer | Namco System 22 | MAME + plugin (Rave Racer only) | **Spring only**: MAME 0.289 doesn't produce their motor command |
| Cruis'n USA, Cruis'n World | Midway V-Unit | MAME + plugin | **Done**: `-output ffb` from the driver's `wheel` output |
| California Speed | Atari Seattle | MAME + plugin | **Done**: `-output ffb` from the driver's `wheel` outputs |
| Cisco Heat | Jaleco | MAME + plugin | **Done**: shaker from the driver's `led2` output |

**Supermodel FFB build (added 11 Dec 2026).** The launcher runs the official Supermodel by default. Any Supermodel
game can be switched in its Menu to antonioneves69/Supermodel, a build of njz3's FFB edition. It adds ENHANCED effects on top of the emulated drive board:
- **Scud Race:** drift pull, slide judder, car and wall hits, landings, surfaces.
- **Sega Rally Championship:** landings, hits, gravel, mud, grass.
- **Sega Rally 2:** ENHANCED PLUS.

The launcher turns these on per game when that build is picked, and updates it from its GitHub releases. All 12
games boot on both builds, and the log shows each ENHANCED switch on. Neither has been tried on a wheel yet. The
author warns that the effects need tuning and are made for direct-drive wheels.

**TeknoParrot doesn't need FFB Arcade Plugin.** It has its own force feedback, FFB Blaster, and it is on in all
10 profiles. The plugin does list all 10 of these games (not Mario Kart GP2), so it stays an option if a game feels
wrong. Turn that game's FFB Blaster off first.

The `scud.zip` that was in the collection held only Scud Race Plus, so both Scud entries ran Plus. A plain Scud Race
set was rebuilt from the MAME 0.285 merged `scud.7z`.

The MAME driver changes and the per-game mapping each need verifying. The first Supermodel and Flycast cells are
taken from their source, but I haven't tested them on a wheel.

## MAME: done

MAME had the values but no code to send them to a wheel. That's now an `ffb` output module in MAME's OSD layer
(`src/osd/modules/output/ffb_output.cpp`), turned on with `-output ffb`. Everything about it is in
[mame-ffb/README.md](mame-ffb/README.md). In short:

- **Per-game table** (`ffb_profiles.h`): the Cruis'n games, California Speed and Cisco Heat use outputs their
  drivers already set. Ace Driver and Victory Lap use a torque word in the game's RAM, which I found by playing
  them headless and matching memory against the steering. The decoding follows FFB Arcade Plugin.
- **SDL 2 haptics**: a constant force for torque, a sine for a shaker, a spring condition for the spring.
- **Options**: `-ffb_gain`, `-ffb_invert`, `-ffb_spring`, `-ffb_device`, and `-ffb_log` to check forces without a wheel.
- **Checked** by driving each game with scripted inputs: the force pushes against the steering (correlation
  −0.84 to −0.97). Still to try on a real wheel.
- **Installed** as `Emulators/mame-ffb/mame.exe`, a build with just these drivers. The launcher uses it.
- **Ridge Racer and Rave Racer** get a centring spring. The byte FFB Arcade Plugin reads for Rave Racer stays at 0
  in MAME 0.289, and nothing else behaved like a motor command. Real force for them needs MAME to emulate the
  System 22 serial link to the motor board.
- **Upstream**: the patch (`mame-ffb/mame0289-ffb-output.patch`) is ready to offer to MAME, from your account.

## TeknoParrot games

Wangan Midnight MT, Initial D, Battle Gear 4 Tuned, Sega Rally 3, Chase H.Q. 2 and GTI Club Supermini Festa are
x86 PC games already. There is nothing to recompile. What they need is a loader that emulates the cabinet's I/O,
dongle and drive board. The open routes:

- **OpenParrot** (open-source sibling of TeknoParrot) for the Windows-based ones. Native FFB means emulating the
  drive board's serial protocol in the loader and sending it to SDL haptics.
- **lindbergh-loader** (open source) for the Lindbergh games (Initial D 4/5, and others).
- Initial D and WMMT come in many versions, each with its own protocol. Scope these one version at a time.

### Ultra Loader instead of TeknoParrot? (checked 11 Dec 2026, Ultra Loader 1.7.5)

Not for these games yet. Of your TeknoParrot games, Ultra Loader's supported list has only **Sega Rally 3**, marked
"working" with wheel, pedals and shifter. Its page doesn't say anything about force feedback for it. Wangan Midnight,
Initial D, Battle Gear 4, Chase H.Q. 2, GTI Club, Mario Kart GP 2 and F-Zero AX aren't on the list. Your Ultra Loader
log also shows it has no RingEdge module, so Initial D 6/8 can't run there. Two practical points:

- Ultra Loader can't be told which game to start from the command line. It starts the game saved in `ultra.ini`
  (`game_path`, with `boot_to_game=1` for cabinet mode). A launcher could only use it by rewriting that file before
  each launch.
- Its force feedback setting is described as "road feel + rumble". Nothing in its manual says a game's own drive-board
  commands reach the wheel.

So TeknoParrot stays for all ten. Ultra Loader is worth checking again as games get added to its list.

### Ultra Loader's in-process cores for Supermodel and Flycast?

Ultra Loader runs Model 3 through Supermodel and Naomi/Atomiswave through Flycast as "in-process" cores: the
emulator is loaded as a module inside Ultra Loader rather than started as its own program. What you'd gain is Ultra
Loader's shared extras (FSR upscaling, frame generation, its wheel and lightgun auto-setup, one settings window).

What you'd likely lose is the reason we use these emulators: **force feedback from the emulated drive board**. Ultra
Loader feeds wheels into "libretro racing cores", which points to the cores using the libretro interface. libretro
has no constant-force effect for wheels, only rumble. Standalone Supermodel sends the drive board's torque, spring
and friction straight to the wheel through SDL; Flycast does the same for F355 and the Atomiswave racers. Model 2
in Ultra Loader is its own core, still "in bring-up"; the current Supermodel dev build already runs the Model 2
racers with their drive board.

None of the core files are installed in your Ultra Loader yet, and there's no wheel to compare on. So this is an
inference from the documentation, not a test. If you want to try it: install the Model 3 core, run Scud Race in both,
and compare the wheel. Until it's shown to pass the drive board's forces through, keep the standalone emulators. For
this launcher, in-process would also mean giving up its own process handling (exit combo, hiding the window).

## Recompilation projects that already exist

These run alongside the emulators, not in place of them. Use them for a game where you want widescreen, online
play or a handheld. All are from Oct to Dec 2026, made heavily with AI tools, and early.

| Project | Game | Notes |
| --- | --- | --- |
| [wanszai/DaytonaUSA2](https://github.com/wanszai/DaytonaUSA2) | Daytona USA 2: Power Edition (Model 3) | Closed source: release binaries only. Windows, Xbox 360 and Series X. Lists FFB, LAN and online play with servers, up to 4K, and Scud Race's track when `scud.zip` is present |
| [LaurentGarcia/sega-rally-recomp](https://github.com/LaurentGarcia/sega-rally-recomp) | Sega Rally Championship Rev B (Model 2A) | Open source (BSD-3). Mac, Windows, Linux; Metal and Vulkan. Has its own FFB (`src/app/ffb.cpp`, `src/runtime/drive_board.h`) |
| [sp00nznet/model3recomp](https://github.com/sp00nznet/model3recomp) | Model 3 board runtime and PowerPC lifter | Plays The Lost World. Step 1.5 boards only so far; the racers need Step 2.x. The base for a Scud Race or Le Mans 24 recomp |
| [sp00nznet/model2recomp](https://github.com/sp00nznet/model2recomp) | Model 2 board runtime (geometry, TGP, tilemaps) | Runtime only, no game yet |
| `docs/daytona-usa-recomp-design.md` in sega-rally-recomp | Daytona USA (Model 2) | A design document (Sep 2026), no code yet |
| [springah/daytona_recomp](https://github.com/springah/daytona_recomp) | Daytona USA's **2011 Xbox 360 remake** | Not the arcade original. Has wheel and FFB settings. Looking for a new maintainer |

I found no recomp for Scud Race, Le Mans 24, ECA, Dirt Devils, STCC, Indy 500, Over Rev, F355 or the Atomiswave and
MAME racers. Dreamcast recomps exist (Street Fighter Alpha 3, early Sonic Adventure work), but none for a Naomi game.

**When a recomp is worth it:** true widescreen without pop-in at the edges, rendering above 60 fps, online play built
into the game, running on weak hardware (Steam Deck, phones, Xbox), mods, and FFB tuned for modern wheels.
**When it isn't:** force feedback alone (an emulator that runs the drive board's own code is already exact), cabinet
setups such as F355's triple screen, and accuracy (an emulator has years of testing behind it). A recomp also covers
only one game and may stop being maintained, and a closed one can't be checked or fixed.

## Linked, not ported

- OutRun 2006: Coast 2 Coast with C2C Multi Input: https://github.com/hyp36rmax/multi-device-input
- San Francisco Rush: The Rock and Rush 2049: https://t3hd0gg.com/project-r/

## Ports as versions, reModel, F-Zero AX (2026-12-11)

- **Ports are versions of their game** (Menu > Version). Force feedback by version:
  - Ports with their own wheel force: wanszai's Daytona 2, Scud Race, Sega Rally, Ridge Racer Collection and Virtua
    Racing; Sega Rally 2 Native (ARCADE / ENHANCED / ENHANCED PLUS); OpenGP (its Controls page).
  - The Daytona USA recomp's force is experimental.
  - OutRun 2006 makes no effects itself. C2C Multi Input adds HYP36Rforce, over your own copy of the game.
- **reModel**: an optional version of the five Model 2 games. Its force-feedback doc has pad rumble only; the wheel
  protocol is decoded but not confirmed, and there is no drive board for daytona or srallyc yet. Supermodel stays
  the default for those games.
- **F-Zero AX**: runs through TeknoParrot's Dolphin and has no force feedback anywhere.
  - The cabinet's wheel is a servo: the game sends it a target position (command 4, about ±56).
  - Dolphin's Triforce code (FZeroAX.cpp, FZeroAXSteeringWheel) decodes that command but uses it only for
    calibration.
  - The way to get force: a Dolphin patch that turns the servo target into an SDL haptic spring or constant force
    toward that position, the same idea as MAME's `-output ffb`.
