# Panel pairing diagnostic boot

This image uses NVIDIA 620.70.06 with V3 patches 1 through 5 and diagnostic
patches 15 and 16. The latter report the installed native display-to-ACPI
mapping and the DRM connector attached to the NVKMS display. This build
supports the same discovery path as V3. It has no handoff coordinator,
switch request interface or automatic policy.

The alternate initramfs and GRUB fragment are staged in this directory.
The extracted image matches all four intended NVIDIA modules and contains
both diagnostics. The GRUB fragment passed `grub-script-check`. The
fragment uses the existing pinned V3 kernel, which matches the current
`/boot/vmlinuz-linux` by SHA-256. The GRUB configuration currently uses
the Arch root UUID in that fragment.

## Controlled boot

Install only after saving work. The commands require an administrator. Stop
if either destination already exists, if the active GRUB config does not
source `custom.cfg`, or if the pinned kernel no longer matches the
expected kernel. Do not replace an existing custom configuration.

```sh
cd /mnt/files/optimus-research/boot-test/panel-pairing
sudo grep -F 'source ${config_directory}/custom.cfg' /boot/grub/grub.cfg
sha256sum /boot/optimus-discovery/vmlinuz-optimus-discovery-diagnostic-v3-7.3.4-arch1-2
sha256sum initramfs-optimus-panel-pairing-7.3.4-arch1-2.img
```

Expected kernel SHA-256 is
`61d6491eb5df5f459dcde87cc513952c7428472774ce5b791d820d394dd54d9b`.
Compare the image hash against `image-verification.json`. Then install the
additional files without changing the default boot entry:

```sh
sudo test ! -e /boot/grub/custom.cfg &&
sudo test ! -e /boot/initramfs-optimus-panel-pairing-7.3.4-arch1-2.img &&
sudo install -m 0644 initramfs-optimus-panel-pairing-7.3.4-arch1-2.img /boot/ &&
sudo install -m 0644 custom.cfg /boot/grub/custom.cfg
```

Choose **Arch Linux - Optimus panel pairing (7.3.4-arch1-2)** at the next
boot. The normal Arch entry remains the recovery path. From the diagnostic
boot run the observer with privilege to read the live ACPI tables:

```sh
sudo python3 /mnt/files/optimus-research/boot-test/panel-pairing/observe-boot.py \
  > /mnt/files/optimus-research/validation/panel-pairing-boot-observation.json
```

The observer requires matching loaded build IDs, unique mapping and
attachment records in the same boot, matching current DRM connector IDs and
paths, and live ACPI table hashes matching the saved tables. A successful
observation establishes a pairing candidate for this boot. The physical
switch and acceptance tests require separate evidence.


## Module directory after a system kernel update

The 21 November diagnostic boot reached emergency mode after the system
upgrade removed /usr/lib/modules/7.3.4-arch1-2. The journal reports unknown
filesystem types vfat and ntfs3 during EFI and data partition mounting.
The frozen initramfs can boot its kernel while post-root mounts still
require that kernel's module directory on the root filesystem.

From the normal Arch boot, restore the saved matching directory with

```sh
sudo python3 /mnt/files/optimus-research/boot-test/panel-pairing/repair-modules.py --install
```

The repair checks all saved file hashes, the diagnostic driver hashes and
essential module versions, stages the complete tree on the root filesystem,
and installs only when the version directory is absent. Save work before
retrying the panel-pairing entry. The current normal kernel and the pinned
diagnostic kernel have separate module directories.
