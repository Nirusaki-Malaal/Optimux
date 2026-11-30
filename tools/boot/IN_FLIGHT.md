# Boot Experiment Status

Historical boot experiment retained with its preparation and observation tools.
These helpers describe the earlier diagnostic/custom-kernel stack and are not
the current userspace installer.

The stock-kernel path uses external modules, a copied distribution kernel image
and a separately verified initramfs. See
[`stock-kernel`](../../components/kernel/handoff/stock-kernel/README.md) for the current implementation.

Before deploying a boot image, audit its actual module payloads and run the
matching disposable root-disk VM test. Keep the normal boot entry available.
Hardware route and display acceptance follow a successful boot.
