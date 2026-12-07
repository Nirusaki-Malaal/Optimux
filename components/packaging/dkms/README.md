# Optimux DKMS

`optimux/0.1.0.<source-hash>` builds the registry, coordinator and patched i915 as external
modules. The distribution's `nvidia` DKMS package retains ownership of NVIDIA's
module files. Its private build copy receives the reviewed Optimux patches
through `/etc/dkms/nvidia.conf`; `/usr/src/nvidia-*` stays unchanged.

The source recipe covers Linux 7.3.6 and NVIDIA 620.73.04/620.85.02. Kernel package
release changes rebuild against the new headers. New upstream source versions
require a reviewed recipe. Unsupported versions keep the stock NVIDIA build and
disable switching, rather than applying partial patches.

Register and build from a source checkout:

```sh
sudo python3 components/packaging/dkms/install.py \
  --linux-archive /path/to/linux-7.3.6.tar.xz
```

The installer checks the upstream archive SHA-256, registers DKMS, installs
update hooks, rebuilds the modules and updates initramfs. It never builds a kernel
or changes GRUB's distribution kernel paths. A reboot loads the rebuilt drivers.
Running graphics modules are never unloaded by the installer.

The mkinitcpio drop-in includes the paired modules and NVIDIA options only in
images with a matched Optimux stack. Stock/LTS images retain their normal options.

The pacman hook refreshes runtime build IDs and initramfs after supported
updates. A boot service selects metadata for the running kernel and loads the
coordinator. The desktop verifier checks the loaded module identities before
allowing a handoff. Evidence and per-kernel status live in
`/var/lib/optimux/dkms`; runtime bundles live in `/opt/optimux/dkms`.

Inspect registration with `dkms status`. Remove the integration by disabling
`optimux-modules.service`, removing the Optimux pacman hook, mkinitcpio drop-in,
initcpio hook and NVIDIA DKMS override/scripts, then running
`dkms remove optimux/<installed-version> --all`. Rebuild the stock
NVIDIA DKMS package and initramfs before rebooting. Removing only the coordinator
while keeping a patched display driver leaves unresolved module dependencies.

The terminal installer runs this component as part of `--source --install all`.
Content-addressed sources are selected through `/usr/src/optimux-current`.
Before deployment it verifies the firmware profile, matching NVIDIA userspace
and headers. It saves boot/module/configuration recovery copies, builds both
DKMS packages, publishes matching runtime metadata and audits the initramfs.
Failure restores those files; pacman package transactions are not reversed.
