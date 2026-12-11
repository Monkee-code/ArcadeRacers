# VRS DirectForce Pro: setup for ArcadeRacers

A checklist for when you plug the wheel back in. Nothing here has been tried on the wheel yet, so the first session
is also a test.

## 1. In the VRS software

| Setting | Set it to | Why |
|---|---|---|
| **Spring: who controls it** (the dropdown next to Spring: device, game, or both) | **Game** (or both) | The launcher's spring, and the springs from MAME and Supermodel, all reach the wheel as game effects. With "Device Effect Only" the wheel ignores them and you feel no spring anywhere. |
| **Spring** slider | **0** | Otherwise it adds to the launcher's spring, and it stays on in games that have real force feedback. |
| Other effects (damping, friction, inertia) | your usual taste | The launcher doesn't change them. |

The exact names in the VRS software may differ a little: look for the dropdown beside Spring.

## 2. In the launcher (ArcadeRacers.exe)

1. **Menu → Set up wheel** if the buttons or pedals don't respond as before.
2. **Menu → Centring springs** should say **on, set per game**.
3. For a game with no force feedback, pick it, then **Menu → Centring spring: N%**. Each press adds 10%; after 100% it
   goes to off. While that row is highlighted you feel the spring on the wheel, so set it by feel. Each game keeps
   its own value.

Starting values (guesses): Crazy Taxi 35%, Crazy Taxi 3 35%, Slip Stream 50%, MAME spring-only games 48%, others 40%.

## Which games get what

| Games | Force from | Spring |
|---|---|---|
| Crazy Taxi, Slip Stream, F-Zero AX, the reModel versions, namco22 Ridge Racer 2 | none of their own | the launcher's, starting 10 s after the game |
| Crazy Taxi 3 (PC) | the game's own shake | the launcher's, if the game hasn't taken the wheel (see below) |
| Ridge Racer, Rave Racer, MAME versions of Dirt Dash and Ridge Racer 2 | MAME: spring only | MAME's, at the strength you set in the Menu |
| Everything else (Supermodel, MAME FFB games, TeknoParrot, ports) | the game itself | none from the launcher |

## Crazy Taxi 3: the one exception

The game sends its own shake, and the wheel's force feedback can only be controlled by one program at a time. If
the game takes it, the launcher's spring gives way, so you get the shake but no spring. To get both:

1. Make a VRS profile with **Spring** above 0 (try about 30–40%).
2. In the launcher, set Crazy Taxi 3's **Centring spring** to off.
3. Load that profile before playing, and your normal profile (Spring 0) afterwards.

## If something is wrong

| Problem | Try |
|---|---|
| No spring in any game | The VRS Spring dropdown is on "Device Effect Only": set it to Game. |
| No spring in one game | Look in `launcher.log` for lines starting `spring:`. "no wheel that can do a spring" means the launcher didn't find the VRS. If you have other force-feedback devices plugged in, put part of the wheel's name in `spring_device` in `launcher.json`. |
| The wheel stops working in a game | That game wants the wheel for itself: set its Centring spring to off. |
| Spring too stiff everywhere | The VRS Spring slider isn't at 0, so it adds to the launcher's. |
| MAME forces push the wrong way | Add `-ffb_invert` to the `mame-ffb` args in `launcher.json`. |
| You'd rather do all springs in the VRS software | **Menu → Centring springs → off**: the launcher then never touches the wheel and MAME adds no spring. |

More detail: the "Centring spring" section of `README.md`.
