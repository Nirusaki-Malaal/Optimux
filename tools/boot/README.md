# Controlled discovery test boot

The local alternate image is `initramfs-optimus-discovery-7.3.4-arch1-2.img`. It contains the four patched NVIDIA modules, verified against their build hashes. It was generated using the current machine's initramfs hooks and a private module tree. No installed modules, normal initramfs or GRUB configuration have been changed.

This is a discovery/initialization test. New code validates the native RM-to-ACPI map, preserves exact panel identity in EDID lookup, and hardens reply handling. It does not add PRE/SWITCH/POST operations, a switching UAPI, niri handoff or automatic policy. Existing NVIDIA MUX initialization may now reach a path that previously failed. Host fault tests and successful builds do not prove firmware behavior or absence of kernel panics.

## Before using the image

Save current work. A test boot restarts the desktop. Retain the normal GRUB entry and its unchanged `initramfs-linux.img` as the fallback. The current runtime reports no lockdown enforcement; all built module vermagic values match 7.3.4-arch1-2. Recheck these facts if the kernel or boot policy changes. The image's modules are unsigned.

The full module build contains objtool warnings. These have not been dismissed as harmless or validated through a hardware boot. Do not install the patched modules globally as a shortcut.

## Optional one-boot procedure

1. Verify the artifact locally with `python /mnt/files/optimus-research/boot-test/verify-image.py`.
2. Copy only the new image into `/boot`:

   ```sh
   sudo install -m 0644 /mnt/files/optimus-research/boot-test/initramfs-optimus-discovery-7.3.4-arch1-2.img /boot/initramfs-optimus-discovery-7.3.4-arch1-2.img
   ```

  3. Reboot when ready. At GRUB, select the existing entry for kernel 7.3.4-arch1-2 and press `e`. On its `initrd` line, replace only the normal `initramfs-linux.img` filename with `initramfs-optimus-discovery-7.3.4-arch1-2.img`, preserving the existing path prefix and any microcode image. Add `drm.debug=0x2` to the kernel command line for the driver's discovery diagnostic. Boot that temporary edit with Ctrl-X or F10. Do not save it as the default.
4. If the test fails to boot, reboot and use the normal unedited entry. There is no MUX actuator to retry. Preserve any error text and the previous boot's kernel log if available.
5. After a successful boot, return to this chat and say the test image was booted. The agent must compare the *loaded* modules' ELF build IDs from `/sys/module/*/notes/.note.gnu.build-id` with `image-manifest.json`; srcversion is supplementary because it can omit changes in prelinked NVIDIA core objects; the installed files' `modinfo` output alone does not establish which modules are running.
6. Capture the test boot's kernel log with:

   ```sh
   sudo journalctl -k -b --no-pager > /mnt/files/optimus-research/validation/discovery-test-boot.log
   ```

The primary observation is the `NVKMS dynamic MUX initialized ... observed route ...` diagnostic, or an explicit unavailable/not-initialized result. The internal panel must still work on Intel. A successful initialization observation is not a successful physical handoff, recovery test or avoided-copy benchmark.

## Local artifacts

- `image-manifest.json`: image/module hashes, expected ELF build IDs/source versions and pretest boot identity.
- `image-verification.json`: extracted-image verification result.
- `module-root`: private module tree used to generate the image.
- `../validation/discovery-initramfs-build.log` and `discovery-initramfs-verification.log`: build and verification evidence.
