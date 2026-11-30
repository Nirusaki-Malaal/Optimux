# External stock-kernel port

This directory is a work in progress, separate from the validated custom-kernel
stack. Neither the kernel image nor DRM core is compiled or replaced here.

Implemented:

- Driver-owned authority epochs, updated through public DRM master callbacks.
- External, separately named endpoint registry with an explicit callback ABI.
- Exact endpoint withdrawal and replacement identities, module references and
  per-driver authority callbacks.
- Mode conversion using the upstream implementation and exported validation
  helpers, retaining its license. DRM core's conversion function is unexported.
- A virtual DRM probe using real SET_MASTER and DROP_MASTER ioctls. It verifies
  stale authority rejection even when the same master object is reacquired.

`run-vm.py` builds only external modules against installed stock headers. It
boots the existing stock kernel image in QEMU with a minimal guest initramfs,
loads the modules, executes the probe and checks for kernel diagnostics. It
never loads the probe on the host or passes through a real GPU. Kernel image
hashes, source hashes, module hashes and scope are retained in validation.

The module and virtual DRM tests pass on stock `7.3.6-arch1-1` and
`6.18.65-1-lts`. This does not prove physical handoff support.

Current production candidate:

The paired coordinator, NVIDIA 620.73.04 modules and i915 module now compile
against stock 7.3.6 Arch headers. PSR metadata belongs to Intel CRTC state and
AUX gating belongs to Intel DP state. The candidate is staged separately from
the stock module installation, with an optional GRUB entry and SDDM session.
The real paired coordinator passes the virtual DRM VM test. Physical switching,
reset, suspend, logout and performance are not verified on this port yet.

Reproduction helpers are `prepare-core.py`, `prepare-nvidia.py`,
`prepare-i915.py`, `run-pair-vm.py`, `stage-local.py` and `install-boot.py`.
These are currently local candidate tools, not a universal distribution installer.
`CURRENT_STATE.md` and the exact validation reports record the installed paths.

Niri is handled by the Optimux CI component. End users install a prebuilt
patched compositor; there is no requirement to compile it on their machine.
Stock unmodified niri does not supply this experimental handoff integration.

## Boot image acceptance

Module files must be copied into the staging root, not symlinked to their host
paths. Absolute links become self-links after initramfs path normalization.
Run `audit_initramfs.py` against the actual image, then `run-root-boot.py`
against a disposable NVMe root disk. `install-boot.py` requires a matching
`--boot-proof` report. This gate validates storage/root boot, not GPU hardware.
