# Corrected DOD status test, v3

V2 loaded verified modules and proved eligibility mask 0x2000. Initialization stopped because our caller used a nonzero outStatus sentinel; the RM handler leaves this field unchanged on success. V3 initializes it to NV_OK while retaining mandatory transport, method-error, size and mapping checks. The transport test now models the real handler and detects the old sentinel bug. No physical MUX switching is added.

Save work, then run:

```sh
sudo python /mnt/files/optimus-research/boot-test/diagnostic-v3/add-grub-entry.py
```

Reboot and select **Arch Linux - Optimus diagnostic v3 (7.3.4-arch1-2)**. The normal default is preserved. Older v1/v2 test entries and their generation hooks are removed; unused older boot image/kernel copies are moved into the GRUB backup directory after the new configuration passes validation and is installed. Research copies remain available. Re-running the installer leaves exactly one v3 entry. If it fails, reboot the normal entry.

Capture:

```sh
sudo journalctl -k -b --no-pager > /mnt/files/optimus-research/validation/discovery-diagnostic-v3-boot.log
```

The agent must verify loaded ELF IDs with this directory's observe-boot.py before interpreting the log. V3 has passed host regression/fault tests, strict compilation, full module build, sequential patch reproduction and extracted initramfs verification, but has not yet been tested on hardware. This does not guarantee absence of kernel faults.
