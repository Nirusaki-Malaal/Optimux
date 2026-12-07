# Optimux

**Dynamic Mux Switching For NVIDIA on Wayland**

<p align="center"><img src="assets/optimux-3d.png" width="160" alt="Optimux"></p>

Switch the laptop's internal panel between Intel and NVIDIA without restarting
the Wayland session. Optimux combines a handoff coordinator, driver modules,
compositor integration, workload policy and a GPUI control application.

## Why I built this

I was frustrated that I couldn't find a working, end-to-end dynamic MUX solution
for my NVIDIA laptop on Wayland. I wanted to change which GPU drives the panel
while keeping my desktop and applications open. Restarting the session every
time defeated the point of having switchable graphics.

Getting there meant coordinating the compositor, both GPU drivers and the
panel's firmware routing. The handoff also had to preserve rendering, capture,
input, scaling and frame pacing. Optimux grew out of trying to make that whole
path work on my machine, with a component layout that can later support more
compositors and hardware.

## Current state

**Experimental alpha, tested on one hardware profile.** Intel → NVIDIA → Intel
switching works on an Acer Predator PHN16-71, BIOS V1.20, with an RTX 4050.
Both directions were checked for a visible desktop and working mouse/keyboard.

The NVIDIA → Intel completion fix passed five live round trips (10 switches)
on 1 December 2026, retaining 165 Hz, scale 1.25 and the compositor process.
No duplicate-flip warning, flip timeout or held state occurred; the user
confirmed normal image and input. See the [hardware test record](docs/validation/nvidia-intel-race-2026-12-01.json).

The current stack uses stock Arch `7.3.6-arch1-1`, patched NVIDIA `620.73.04`
and CI-built niri with patched Smithay. The kernel image is unchanged; driver
and coordinator changes are external modules. Users install a prebuilt compositor
instead of compiling it locally.

The GUI, policy and terminal installer are available. Automatic switching was
tested with video and game workloads on the earlier runtime. The current
stock-kernel session is in Manual mode and needs fresh Auto commissioning.
Logout/login, suspend/resume, shutdown and recovery still need full validation
on this module port. KWin, GNOME and other hardware profiles are not supported yet.

## Application

Manual GPU controls:

![Optimux manual controls with Intel driving the panel at 165 Hz](assets/screenshots/manual-control.png)

Auto controls in observe mode, captured in the earlier UI:

![Optimux Auto controls and application rules in observe mode](assets/screenshots/auto-observe.png)

## Benchmarks

### Intel, stock-kernel runtime

Measured on **Intel**, at 1920 × 1200, configured 165.002 Hz and scale 1.25,
on 30 November 2026. The workload toggled overview 32 times after warm-up;
four complete timing windows covered 8.02 seconds of animation.

| Measurement | Result |
| --- | ---: |
| Sampled panel refresh | 164.634 Hz |
| Frame interval p95 | 12.148 ms |
| Render-submit p95 | 2.130 ms |
| Composition p95 | 1.552 ms |
| CPU transfer attempts / GPU shadow copies | 0 / 0 |
| Skipped refresh periods | 119 of 1,320, about 9.0% |

The p95 values are the worst per-window measurements. Render-submit measures
CPU/driver submission, not GPU execution. Presentation still misses refresh
periods, so this is not a constant 165 FPS result. A matching stock-kernel NVIDIA run and
unmodified-compositor comparison are pending.

### NVIDIA, earlier runtime

Recorded on 29 November 2026 with the panel routed to NVIDIA. This test used
32 overview transitions at 0.15-second dwell. Relaunching Noctalia on the native
NVIDIA renderer reduced copies and improved the measured presentation cadence.

| Measurement | Before native shell launch | After native shell launch |
| --- | ---: | ---: |
| Observed completion FPS, including dwell | 113.9–120.9 | 146.6–156.0 |
| Render-submit p95 | 3.77–3.84 ms | 3.24–3.46 ms |
| Frame preparation p95 | 0.91–0.93 ms | 0.56–0.59 ms |
| GPU shadow copies per timing window | 369–374 | 121–146 |
| Skipped refresh periods per timing window | 88–103 | 18–37 |
| CPU transfer attempts | 0 | 0 |

Hardware refresh sampled 165.018 Hz after the change. These are ranges across
recorded windows, not maximum FPS or input-latency measurements. The NVIDIA and
Intel runs use different runtimes and dwell times, so they are not a direct
GPU comparison. See [benchmark details](docs/performance.md) and the
[NVIDIA result record](docs/benchmarks/nvidia-overview-2026-11-29.json).

## Architecture

```mermaid
flowchart TD
    UI[GPUI control application] --> Policy[Policy service]
    Workloads[Workload sensors and app rules] --> Policy
    Policy --> Adapter[Compositor adapter]
    Adapter --> Niri[niri renderer and output handoff]
    Niri --> Coordinator[Kernel handoff coordinator]
    Coordinator --> Intel[Intel driver endpoint]
    Coordinator --> NVIDIA[NVIDIA driver endpoint]
    Adapter --> Shell[Optional Noctalia integration]
```

Policy decides when to request a switch. The compositor adapter owns session
integration; the coordinator and driver endpoints own hardware routing and
resource lifetime. Platform profiles identify the panel and firmware pairing.
Noctalia integration is optional.

Components have separate source, build and installation paths. Updates stage
candidates without replacing the distribution compositor or interrupting a
running session. See [component contracts](docs/architecture.md) and
[source layout](docs/source-layout.md).

Hardware identity and panel pairing are defined in [platform profiles](components/platforms/README.md).
Only the Acer profile has physical validation so far.

## Future goals

| Area | Next goal |
| --- | --- |
| Installation | Clean-machine setup and version-matched external-module packages |
| Performance | Reduce missed presentation deadlines and compare both routes with native baselines |
| Session lifecycle | Validate logout/login, suspend/resume, shutdown and recovery on the stock-module runtime |
| Auto mode | Commission the current runtime and run longer video/game workload tests |
| Compositors | Add KWin and GNOME/Mutter adapters behind the shared policy contract |
| Hardware | Add validated panel/firmware profiles and more kernel versions |
| Updates | Expand CI builds and rebuild recipes while preserving rollback |

## Install

The TUI downloads checksummed, prebuilt userspace components for **Arch Linux
x86-64**. GUI/policy installation currently requires a compatible Optimux runtime.
Generic kernel-module deployment is pending.

```sh
curl -fsSL https://raw.githubusercontent.com/Nirusaki-Malaal/Optimux/main/install.sh | sh
```

Arrow keys navigate, Space selects, I installs and R rolls back the control
release. Installation does not switch GPUs, enable Auto or restart the desktop.
Launch **Optimux** from the desktop menu after installing GUI + policy.

See the [installation guide](docs/installation.md) for custom paths and
noninteractive commands.

## Terminal control

Run `optimux` to open the session dashboard. It brings GPU selection, Auto/Manual
mode, power diagnostics, application rules, logs and update status into one menu.
GPU selection is disabled in Auto mode and while a driver reboot is pending.

```sh
optimux                 # Dashboard
optimux status          # Overview screen
optimux power           # Live power screen
optimux mode manual
optimux switch nvidia   # Or intel
optimux logs            # Scrollable log viewer
optimux updates         # Update status
optimux rules           # Application rules
optimux power --json    # Machine-readable output
optimux gui
```

Power, activity, updates and rules have their own terminal pages. Tab or 1–5
switches pages; Esc returns to the overview. Raw JSON requires `--json`.

Advanced policy commands remain available through `optimux policy`, for example
`optimux policy rule APP_ID`. `optimux gui` opens the graphical application;
`optimux session` is reserved for desktop-session startup. The public command
is `optimux`; launcher helpers stay inside the installation. The dashboard is included in new control builds;
previously published archives need an updated control component.

## License

Optimux's original code is licensed under [GPL-3.0](LICENSE). Bundled upstream
code and dependencies retain their own licenses and notices, including the
[NVIDIA source terms](components/drivers/nvidia/COPYING) and
[Smithay license](components/compositors/niri/recipe/SMITHAY-LICENSE.txt).

### Install current Git userspace

For a machine with a compatible Optimux runtime already installed:

```sh
python3 installer/cli.py --source --install control
```

This builds the checkout's GUI and policy instead of downloading the catalog's
release. See [source installation](installer/README.md#install-the-git-checkout)
for dependencies and the curl command. Source userspace installation does not
supply newer driver or compositor components.
