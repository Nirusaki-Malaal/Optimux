# Linux 7.3 RTD3 backport

NVIDIA 620.73.04 opens its PCI sysfs configuration file during probe.
Linux 7.3 starts kernel threads in nullfs. The open fails with ENOENT,
leaving `sysfs_config_file` NULL and RTD3 unavailable despite `0x02`.

`1512-init-fs.patch` is the unmodified patch from
[NVIDIA PR #1512](https://github.com/NVIDIA/open-gpu-kernel-modules/pull/1512),
by Hugo Sales. Provenance and digest are in `upstream.json`.
It scopes the file lookup to init's filesystem and keeps capability checks.

Apply to an isolated NVIDIA source tree before building external modules:

```sh
python3 apply.py /path/to/nvidia-source
```

The helper checks contexts before applying and accepts an already-applied
patch. Unknown source contexts fail without modifying the tree.
Stock-kernel preparation also invokes it. The legacy 620.70.06 handoff
patch series remains unchanged.

## Reproduction

`reproducer` extracts the upstream sysfs-check function and runs it from
both module insertion context and a kernel thread, using the actual PCI
sysfs file on this laptop. It performs no PCI writes, driver rebind,
GPU switch or suspend. The reduced state struct contains only the file
pointer accessed by the function. This isolates the failing filesystem
path; it does not execute the complete NVIDIA probe or prove GPU suspend.

```sh
make -C /lib/modules/$(uname -r)/build M="$PWD/reproducer" modules
sudo insmod reproducer/rtd3_probe.ko
sudo rmmod rtd3_probe
sudo insmod reproducer/rtd3_probe_fixed.ko
sudo rmmod rtd3_probe_fixed
sudo journalctl -k -g optimux_rtd3_probe
```

Observed on Linux 7.3.6: original caller PASS, original kernel thread FAIL
with ENOENT, patched kernel thread PASS. The separate unscoped open still
fails in the patched test, confirming the filesystem scope matters.
The loaded NVIDIA module also has a NULL sysfs configuration pointer.
Physical RTD3 suspend and subsequent wake require a boot with the candidate
module and remain unverified until that hardware test passes.
