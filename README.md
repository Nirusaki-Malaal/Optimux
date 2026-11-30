# Optimux

**Dynamic Mux Switching For NVIDIA on Wayland**

<p align="center"><img src="assets/optimux-3d.png" width="160" alt="Optimux"></p>

Switch the laptop's internal panel between Intel and NVIDIA without restarting
the Wayland session. Optimux combines a handoff coordinator, driver modules,
compositor integration, workload policy and a GPUI control application.

## Current state

**Experimental alpha, tested on one hardware profile.** Intel → NVIDIA → Intel
switching works on an Acer Predator PHN16-71, BIOS V1.20, with an RTX 4050.
Both directions were checked for a visible desktop and working mouse/keyboard.

The current stack uses stock Arch `7.3.6-arch1-1`, patched NVIDIA `620.73.04`
and CI-built niri with patched Smithay. The kernel image is unchanged; driver
and coordinator changes are external modules. Users install a prebuilt compositor
instead of compiling it locally.

The GUI, policy and terminal installer are available. Automatic switching was
tested with video and game workloads on the earlier runtime. The current
stock-kernel session is in Manual mode and needs fresh Auto commissioning.
Logout/login, suspend/resume, shutdown and recovery still need full validation
on this module port. KWin, GNOME and other hardware profiles are not supported yet.

## Benchmarks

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
periods, so this is not a constant 165 FPS result. A matching NVIDIA run and
unmodified-compositor comparison are pending. See [benchmark details](docs/performance.md).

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

The repository is currently private, so anonymous curl access is unavailable.
Until it is public, use an authenticated GitHub CLI session:

```sh
gh api -H 'Accept: application/vnd.github.raw+json' \
  repos/Nirusaki-Malaal/Optimux/contents/install.sh | sh
```

Arrow keys navigate, Space selects, I installs and R rolls back the control
release. Installation does not switch GPUs, enable Auto or restart the desktop.
Launch **Optimux** from the desktop menu after installing GUI + policy.

The [installation guide](docs/installation.md) includes authenticated curl,
custom paths and noninteractive commands.

## License

Optimux's original code is licensed under [GPL-3.0](LICENSE). Bundled upstream
code and dependencies retain their own licenses and notices, including the
[NVIDIA source terms](components/drivers/nvidia/COPYING) and
[Smithay license](components/compositors/niri/recipe/SMITHAY-LICENSE.txt).
