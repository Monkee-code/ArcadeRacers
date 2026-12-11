# MAME with native force feedback (`-output ffb`)

A small addition to MAME 0.289 that drives a force feedback wheel for these racers, inside MAME and without
FFB Arcade Plugin. It's an OSD output module, `src/osd/modules/output/ffb_output.cpp`, plus a per-game table in
`ffb_profiles.h`.

The build is installed at `Emulators/mame-ffb/mame.exe`. Your regular MAME in `Emulators/mame` is
unchanged. The build contains only the four drivers below: Namco System 22, Midway V-Unit, Atari Seattle and
Jaleco Cisco Heat, 95 sets in all. Its cfg and nvram folders are its own, next to the exe.

## Games

| Game | Where the force comes from | Checked in MAME 0.289 (headless, scripted driving, no wheel) |
|---|---|---|
| Cruis'n USA, Cruis'n World | the driver's `wheel` output (the motor latch) | Force follows the wheel back to centre: correlation −0.97 with steering. Full range used |
| California Speed | the driver's `wheel` / `wheel_motor` outputs | Force opposes steering: correlation −0.68 (the game adds road effects on top). Its boot-time wheel test also drives the motor |
| Cisco Heat | the driver's `led2` output (the shaker motor) | Shaker switches on and off |
| Ace Driver, Ace Driver: Victory Lap | the torque word the game keeps at `0x10000148` in main RAM, scaled by 1/643 | Force opposes steering: correlation −0.84 (Ace Driver, raw value) and −0.89 (Victory Lap, final force) |
| Ridge Racer, Rave Racer | none: a centring spring | MAME doesn't produce these games' motor command (see below) |

Forces are signed: positive pushes the wheel to the right. They were only checked from the force log. The direction
and strength on a real wheel are still to be tried; if a game pulls the wrong way, add `-ffb_invert`.

**Ridge Racer and Rave Racer.** FFB Arcade Plugin reads a byte that the System 22 sound/IO MCU keeps for its motor
board. In MAME 0.289 that byte stays at 0 during races in both games. Nothing else in the MCU's RAM or its port
registers followed the steering like a motor command. So these games get a centring spring until MAME emulates
the motor link (Namco's serial port to the motor PCB).

## Options

| Option | Default | |
|---|---|---|
| `-output ffb` | | turns the module on |
| `-ffb_device NAME` | first wheel found | part of the wheel's name, if you have more than one force feedback device |
| `-ffb_gain 0-100` | 100 | strength (the launcher passes 80) |
| `-ffb_invert` | off | reverses the direction |
| `-ffb_spring 0-100` | 0 | a centring spring added to every game |
| `-ffb_log FILE` | | writes every change of force, with the game's raw value |

The wheel is reached through SDL's haptic API (SDL 2 is linked into the exe), with a constant-force effect for
torque, a sine for a shaker and a spring condition for the spring.

## Files

- `mame0289-ffb-output.patch`: the change against MAME tag `mame0289` (5 files, 614 lines added).
- `test_profiles.cpp`: standalone tests of the decoding against the plugin's formulas:
  `g++ -std=c++17 -I<mame>/src/osd/modules/output test_profiles.cpp`.

## Building

In an MSYS2 MinGW64 shell, after `git apply mame0289-ffb-output.patch` in a MAME 0.289 checkout:

```
export OS=Windows_NT
make SUBTARGET=ffbracers SOURCES=src/mame/namco/namcos22.cpp,src/mame/williams/midvunit.cpp,src/mame/williams/seattle.cpp,src/mame/jaleco/cischeat.cpp OSD=windows USE_SDL=1 PTR64=1 TOOLS=0 NOWERROR=1 -j16
```

Leave out `SUBTARGET` and `SOURCES` for a full MAME. The module needs `USE_SDL=1` on Windows; without it, `ffb` is
listed as unavailable.

## Upstream

The patch is written to MAME's conventions so it could be offered to MAME as a pull request. That needs your
GitHub account, so it hasn't been sent. MAME may prefer the per-game table to live in the drivers, as outputs, rather
than in the OSD layer; Ace Driver's RAM read is the part they're most likely to question.
