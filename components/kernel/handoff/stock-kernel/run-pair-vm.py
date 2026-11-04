#!/usr/bin/env python3
"""Exercise the real paired coordinator against virtual DRM devices only."""
import importlib.util
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('stock_vm', HERE / 'run-vm.py')
vm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vm)
cache = Path('/home/nirusaki/.cache/optimus-research/stock-compat/pair-stock-7.3.6')
cache.mkdir(parents=True, exist_ok=True)
core = cache.parent / 'core-stock-7.3.6'
validation = HERE.parents[1] / 'validation'
kernel = Path('/boot/vmlinuz-linux')
before = vm.sha(kernel)
vm.run(['cc', '-Wall', '-Wextra', '-Werror', '-O2', '-static',
        str(HERE / 'guest_pair_init.c'), '-o', str(cache / 'init')],
       validation / 'stock-pair-guest-build.log')
files = [('init', cache / 'init', 0o100755),
         ('registry.ko', HERE / 'optimus_registry.ko', 0o100644),
         ('coordinator.ko', core / 'drm_handoff.ko', 0o100644),
         ('pair.ko', HERE / 'optimus_pair_probe.ko', 0o100644)]
vm.initramfs(files, cache / 'initramfs.cpio')
command = ['qemu-system-x86_64', '-enable-kvm', '-m', '512M', '-smp', '2',
           '-kernel', str(kernel), '-initrd', str(cache / 'initramfs.cpio'),
           '-append', 'console=ttyS0 rdinit=/init panic=-1 loglevel=6',
           '-display', 'none', '-serial', 'stdio', '-monitor', 'none',
           '-no-reboot', '-vga', 'none', '-nic', 'none']
logpath = validation / 'stock-pair-7.3.6-vm.log'
vm.run(command, logpath, timeout=60)
log = logpath.read_text()
diagnostics = [line for line in log.splitlines()
               if re.search(r'WARNING:|BUG:|Call Trace:|Kernel panic', line)]
passed = 'STOCK_PAIR_RESULT=pass' in log and not diagnostics and before == vm.sha(kernel)
result = dict(passed=passed, kernel_image_sha256=before, kernel_image_unchanged=before == vm.sha(kernel),
              scope='Real coordinator and virtual DRM pair. No GPU passthrough or physical handoff.',
              kernel_recompiled=False, compositor_recompiled=False, host_modules_loaded=False,
              physical_switch_tested=False, diagnostics=diagnostics, command=command,
              files={name:vm.sha(path) for name,path,_ in files})
(validation / 'stock-pair-proof.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps(dict(passed=passed, diagnostics=diagnostics)))
raise SystemExit(0 if passed else 1)
