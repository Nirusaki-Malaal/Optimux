# Diagnostic v2 boot

The first hardware boot loaded all four patched modules, kept the Intel panel working, and reported MUX not initialized. This follow-up rejects eligibility error masks and reports eligibility, mapping, DOD, EDID and init failure stages. It adds no physical switch operations. Host fault tests, strict object compilation, full modules build, four-patch reproduction and extracted image verification passed. Hardware behavior of v2 is untested.

Save work, then run:

```sh
sudo python /mnt/files/optimus-research/boot-test/diagnostic-v2/add-grub-entry.py
```

The installer copies the verified image, pins the matching kernel below /boot/optimus-discovery, appends a separate diagnostic-v2 entry without regenerating existing entries, validates GRUB syntax and retains a backup. It also installs a distinct generation hook. It leaves the normal default and first test entry intact. It requires the installed kernel still be 7.3.4-arch1-2 and refuses different existing test artifacts.

Reboot and manually select **Arch Linux - Optimus diagnostic v2 (7.3.4-arch1-2)**. If it fails, reboot the normal unedited Arch entry.

After boot, capture:

```sh
sudo journalctl -k -b --no-pager > /mnt/files/optimus-research/validation/discovery-diagnostic-v2-boot.log
```

Return to chat. The agent must run this directory's observe-boot.py and compare all four loaded ELF build IDs before interpreting the log. Original test image and manifest remain frozen. This is not an Advanced Optimus switching test or a guarantee against kernel faults.
