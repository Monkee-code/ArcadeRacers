# Dolphin-FFB: wheel force feedback for F-Zero AX (Triforce)

> **Archived on 2026-12-11.** The built emulator (`Emulators/Dolphin-FFB`) and its source tree were
> deleted at the user's request; F-Zero AX stays on TeknoParrot. This folder keeps the patch to rebuild it:
> clone dolphin-emu/dolphin at the commit in `base-commit.txt`, `git submodule update --init --recursive`,
> `git apply dolphin-triforce-ffb.diff` (plus `build-with-vs2022.diff` if building with VS 2022), then run
> `build.cmd` from the folder that contains the `dolphin-ffb` clone. Paths below refer to the old install.

A portable build of upstream Dolphin (commit in `Docs/base-commit.txt`, 2026-12-10) with
one addition: the force commands F-Zero AX sends to its cabinet wheel are passed on to a force
feedback wheel on this PC, through SDL haptics.

It can replace TeknoParrot's Dolphin (CrediarDolphin) or upstream Dolphin for F-Zero AX.
Nothing in TeknoParrot or the ROMs was changed.

## What changed

- **Where the forces come from.** The F-Zero AX cabinet wheel is a position servo on the
  Triforce baseboard's serial port A. Dolphin already decodes its commands
  (`Core/HW/Triforce/FZeroAX.cpp`). The build adds a listener that only reads them:
  - `00 01` / `00 00`: motor power on or off. Off means no force at all.
  - `01 7f 7f`: "set maximum", here 255 (full). It scales the force.
  - `04 hi lo`: "move steering wheel", a target position of about ±56.
  - `7f`: reset, which turns the force off.
- **What the wheel does.** In the default **spring** mode, the wheel's own spring effect pulls
  it toward the commanded position: centre = servo ÷ 64, the same mapping as the upstream WIP
  PR dolphin-emu/dolphin#14558. The spring is as stiff as the wheel allows. The gain caps its
  force. A wheel without a spring effect gets a proportional constant force instead, computed
  from the wheel position the game reads. **torque** mode is an alternative that treats the
  command as a force.
- **Safety.** Effects run in 400 ms pieces that are renewed while the game keeps talking to
  the wheel. If emulation pauses, stops or stalls, the wheel goes slack within half a second.
  The wheel's built-in autocentre is turned off while the game drives it.
- **Emulation is unchanged.** The emulated wheel answers the game exactly as in upstream
  Dolphin. The patch only listens. (Dolphin's AGENTS.md asks AI agents not to change emulated
  hardware behaviour.)

Source patch: `Docs/dolphin-triforce-ffb.diff` (new files `WheelForceFeedback.*` in Core and
`WheelHaptic.*` in InputCommon, plus small hooks in `FZeroAX.*`, settings and CMake).
`Docs/build-with-vs2022.diff` is a separate, build-only change. Upstream now requires Visual
Studio 2026, and this PC has VS 2022 17.14, so the diff relaxes that compiler check. It builds
and runs fine with VS 2022. `Docs/build.cmd` is the build script (Ninja, Release x64). The
source tree is in `<your code folder>\dolphin-ffb`.

## Settings (gain etc.)

Edit `User\Config\Dolphin.ini`, section `[Triforce]`:

| Key | Default | Meaning |
|---|---|---|
| `FFBEnable` | `True` | Turns the effect on or off. |
| `FFBGain` | `100` | Strength in %, 0–200. In spring mode it is the force cap (above 100 only helps when the game lowers "set maximum"). In torque mode it scales the force. |
| `FFBMode` | `spring` | `spring` (position servo) or `torque`. |
| `FFBInvert` | `False` | Set to `True` if the wheel pulls the wrong way. |
| `FFBDevice` | empty | Part of the wheel's name, if more than one FFB device is connected (e.g. `G29`). Empty = the first device with constant force. |
| `FFBLog` | `False` | Writes `User\Logs\TriforceFFB.csv`: every wheel command and the resulting force. |

The same keys work on the command line without editing the file, for example from the
launcher: `-C Dolphin.Triforce.FFBGain=60 -C Dolphin.Triforce.FFBInvert=True`.

## Running F-Zero AX

```
Dolphin.exe -b -e "PC\F-Zero AX (Japan) (Rev E).iso"
```

- Map the wheel, pedals and buttons once: run `Dolphin.exe`, Controllers > Port 1 >
  Configure. F-Zero AX reads **Main Stick X** = steering, **R-Analog** = gas,
  **L-Analog** = brake, **Start**, **A** = boost, **D-pad** = view buttons,
  **Triforce: Coin / Service / Test**.
- `User\Triforce\segaboot.gcm` was copied from TeknoParrot's CrediarDolphin. Without it,
  Dolphin shows a blocking "Failed to open segaboot.gcm" warning on every boot. It is also
  what the Test button needs.
- The ISO path in TeknoParrot's FZeroAX.xml (`ROMs\teknoparrot\F-Zero AX (Triforce) (Rev E)
  [JAP][SBGG].iso`) does not exist. That folder is empty. The image is in `PC`.

## Test results (no wheel connected: checked by logs only)

No force feedback wheel was connected, so the effect was checked through the force log, not
by feel. A scripted controller (Dolphin input expressions) swept the steering, gas and brake.

- On boot, the game resets the wheel board three times, powers the motor on and runs its
  motor calibration ("Motor Initializing."): target **−32** for about 3 s, then **+32** for
  about 3 s, then **−8**. The log follows every command: spring centre −0.50, +0.50, −0.125,
  active only while the motor is powered (`Docs/TriforceFFB-boot-log.csv`, 117 servo
  commands at about 16 per second).
- **Not reached: attract mode and racing.** In this upstream Dolphin build, F-Zero AX **Rev E**
  stops after motor calibration on a screen listing HANDLE UP/DOWN/LEFT/RIGHT, GAS and BRAKE,
  and sends no further wheel commands. The same happens with the FFB code disabled
  (`FFBEnable=False`), so it is upstream emulation behaviour, not this patch. TeknoParrot's
  Dolphin names a "Disable Motor Setup (Rev. E)" patch for this game, which suggests Rev E's
  motor setup is a known sticking point. Until that is solved, keep TeknoParrot as the
  launcher's default for F-Zero AX. Whether the in-race forces feel right is still untested.
