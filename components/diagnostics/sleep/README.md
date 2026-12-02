# Suspend stall capture

This optional diagnostic records kernel task stacks and dmesg before sleep, then
at 15, 30, 60, 120 and 240 seconds of awake time. It helps locate hangs that happen
in PM notifiers before the kernel freezes processes. It cannot record a firmware
hang after processes have frozen.

The systemd drop-in starts the capture as a separate system service and stops it
when the sleep command finishes. It does not suspend, switch GPUs, change freezer
settings, or open GPU devices. Evidence is root-readable under
`/var/lib/optimux/sleep`. Captures use direct file fsync so completed snapshots
survive a later forced restart.

Install `capture.py` as `/usr/lib/optimux/sleep-capture.py`, the service under
`/etc/systemd/system`, and the drop-in under
`/etc/systemd/system/systemd-suspend.service.d`. Reload systemd afterward.
Remove the drop-in to disable capture. This diagnostic is not a sleep fix.
