# NVIDIA driver component

This directory contains the Optimux NVIDIA patch series and changed-source
overlays. It is not a complete NVIDIA driver checkout.

- `patches/`: incremental changes and source provenance.
- `panel-recovery/`: disconnected native-MUX panel link recovery.
- `runtime-power/`: reviewed Linux 7.3 RTD3 backport and runtime reproducer.
- `overrides/`: modified source files and host regression tests.
- `UPSTREAM.md`: original NVIDIA build and compatibility documentation.
- `COPYING`: upstream licensing.

Apply the series to its recorded baseline before building external modules.
Keep kernel modules, GSP firmware and NVIDIA userspace versions matched. The
current runtime uses NVIDIA 620.73.04; older experiments used 620.70.06.

The terminal installer handles userspace components. Generic NVIDIA-module
installation and support for additional laptop profiles remain separate work.
