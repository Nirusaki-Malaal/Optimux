# Current implementation

## Working profile

| Item | Value |
| --- | --- |
| Machine | Acer Predator PHN16-71, BIOS V1.20 |
| GPUs | Intel integrated graphics and RTX 4050 |
| Kernel | Stock Arch 7.3.6-arch1-1 |
| NVIDIA | 620.73.04 with Optimux patches |
| Compositor | CI-built niri 26.04 with patched Smithay |
| Panel | 1920×1200, configured 165 Hz, scale 1.25 |

All eight required loaded module build IDs match the staged candidate. The
operator completed Intel → NVIDIA → Intel and reported working image/input and
performance. The coordinator returned idle without an error.

The kernel image was not recompiled. Registry, coordinator, i915 and NVIDIA
changes are external modules. The compositor is installed from a CI artifact.

## Boot fix

The first initramfs contained absolute module symlinks that became self-links.
NVMe could not load, and boot entered emergency mode. Staging now copies real
module files. The failing image reproduces emergency mode in QEMU; the fixed
image mounts a disposable NVMe/ext4 root and executes PID1. The image audit
checks all 55 module payloads and their dependencies.

## Packages

The GUI, policy and prebuilt compositor are installed. The stock-module test
entry is separate from the normal boot entry. The TUI packages userspace
components; generic kernel-module deployment remains profile-specific.

Current policy mode is Manual with live Auto execution disabled. Previous Auto
video/game tests used an earlier runtime and do not commission this session.

## Remaining validation

- NVIDIA performance capture on the stock-module runtime.
- Logout/login, suspend/resume, shutdown and recovery on the new module port.
- Longer Auto workload runs after commissioning.
- Additional hardware, kernel versions and compositor adapters.
- Clean-machine installation and update/rebuild recipes.

[Performance results](../performance.md) records the current Intel benchmark.
Historical design documents describe earlier milestones; this file is the
current status reference.
