# Implementation progress

## Complete

- Manual panel handoff in both directions on the tested Acer profile.
- Native compositor renderer selection after handoff.
- External registry/coordinator modules on the stock Arch kernel.
- Driver-owned authority, PSR completion metadata and Intel AUX reservation.
- Matching NVIDIA/i915 module builds and build-ID checks.
- Prebuilt niri CI artifacts, component packages and GUI installation.
- Real root-disk boot reproduction and the initramfs module-file fix.

## In progress

- Current-runtime frame-pacing and latency measurements.
- TUI installation and clean-machine acceptance.
- Stock-runtime lifecycle and Auto validation.
- Portable update recipes and additional profiles/adapters.

[Current state](CURRENT_STATE.md) contains the tested versions and remaining
acceptance gates. Commit count and passing component tests are tracked
separately from hardware acceptance.
