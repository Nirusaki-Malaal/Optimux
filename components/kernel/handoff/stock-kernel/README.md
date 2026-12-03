# Stock-kernel module port

The tested target is Arch `7.3.6-arch1-1`. Kernel and DRM-core layouts remain
unchanged. The port uses an external registry/coordinator and modified i915 and
NVIDIA modules.

- Authority epochs live in driver-owned state and use DRM master callbacks.
- Intel PSR completion is tied to the exact current CRTC commit.
- Intel AUX reservation uses driver-owned state and the existing AUX mutex.
- Module build IDs, compositor hash and current session are checked before use.

## Tools

| Tool | Purpose |
| --- | --- |
| `prepare-core.py` | Adapt the paired coordinator to the stock SDK |
| `prepare-nvidia.py` | Adapt a patched NVIDIA tree |
| [`drivers/i915/prepare.py`](../../../drivers/i915/prepare.py) | Apply the checked stock-kernel i915 overlay |
| `run-vm.py` | Virtual DRM registry/authority tests |
| `run-pair-vm.py` | Real coordinator with a virtual DRM pair |
| `stage-local.py` | Stage matching modules and runtime |
| `audit_initramfs.py` | Check actual module payloads and dependencies |
| `run-root-boot.py` | Boot a disposable NVMe/ext4 root |
| `install-boot.py` | Add an optional verified boot/session entry |

Module payloads must be regular files. Absolute host-module symlinks become
self-links inside initramfs. Boot deployment requires the full image audit and
a matching `--boot-proof` report.

These tools currently retain local development paths. The source is available
for the tested profile; a universal DKMS installer is still pending. VM tests
cover registry, authority and root boot. GPU behavior requires hardware tests.

Local staging takes `--kernel`, `--kernel-image`, `--modules` and
`--platform-profile` inputs. The module inventory is a JSON object mapping
module names to built `.ko` paths (or records with a `path` field). Required
registry, coordinator, i915 and NVIDIA entries must match the target kernel.
The NVIDIA version is read from the supplied module. Hardware/firmware identity
is checked before staging and again before boot-entry installation.
