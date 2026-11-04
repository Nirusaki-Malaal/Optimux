#!/usr/bin/env python3
"""Build only external modules and test them in an unmodified stock kernel."""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

SOURCE = Path(__file__).resolve().parent
ROOT = SOURCE.parents[1]

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def run(command, log, timeout=180):
    with log.open('w') as stream:
        subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT,
                       timeout=timeout, check=True)

def initramfs(files, target):
    # newc supports device nodes without requiring a privileged host mknod.
    output = bytearray()
    entries = [('dev', b'', 0o040755, 0, 0),
               ('dev/console', b'', 0o020600, 5, 1)]
    entries += [(name, path.read_bytes(), mode, 0, 0)
                for name, path, mode in files]
    entries += [('TRAILER!!!', b'', 0, 0, 0)]
    for ino, (name, data, mode, major, minor) in enumerate(entries, 1):
        encoded = name.encode() + b'\0'
        fields = [ino, mode, 0, 0, 1, 0, len(data), 0, 0, major, minor,
                  len(encoded), 0]
        output += b'070701' + ''.join(f'{x:08x}' for x in fields).encode()
        output += encoded
        output += b'\0' * (-len(output) % 4)
        output += data
        output += b'\0' * (-len(output) % 4)
    target.write_bytes(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernel', required=True)
    parser.add_argument('--image', type=Path, required=True)
    parser.add_argument('--cache', type=Path,
        default=Path('/home/nirusaki/.cache/optimus-research/stock-compat'))
    args = parser.parse_args()
    if not re.fullmatch(r'[a-zA-Z0-9._+-]+', args.kernel):
        parser.error('Invalid kernel release')
    build = Path('/usr/lib/modules') / args.kernel / 'build'
    if (build / 'include/config/kernel.release').read_text().strip() != args.kernel:
        parser.error('Header release mismatch')
    image = args.image.resolve(strict=True)
    before = sha(image)
    cache = args.cache / ('registry-' + args.kernel)
    cache.mkdir(parents=True, exist_ok=True)
    sources = ['Makefile', 'registry.c', 'registry.h', 'mode.c', 'authority.h',
               'authority_probe.c', 'guest_init.c']
    source_hashes = {}
    for name in sources:
        shutil.copy2(SOURCE / name, cache / name)
        source_hashes[name] = sha(cache / name)
    prefix = ROOT / 'validation' / ('stock-registry-' + args.kernel)
    run(['make', '-C', str(build), 'M=' + str(cache), 'W=1', '-j4', 'modules'],
        Path(str(prefix) + '.build.log'))
    run(['cc', '-Wall', '-Wextra', '-Werror', '-O2', '-static',
         str(cache / 'guest_init.c'), '-o', str(cache / 'init')],
        Path(str(prefix) + '.init-build.log'))
    for name in ['optimus_registry', 'optimus_authority_probe']:
        vermagic = subprocess.check_output(
            ['modinfo', '-F', 'vermagic', str(cache / (name + '.ko'))], text=True)
        if vermagic.split()[0] != args.kernel:
            raise RuntimeError('Module release mismatch')
    ramdisk = cache / 'initramfs.cpio'
    initramfs([('init', cache / 'init', 0o100755),
               ('registry.ko', cache / 'optimus_registry.ko', 0o100644),
               ('probe.ko', cache / 'optimus_authority_probe.ko', 0o100644)], ramdisk)
    vm_log = Path(str(prefix) + '.vm.log')
    command = ['qemu-system-x86_64', '-enable-kvm', '-m', '512M', '-smp', '2',
        '-kernel', str(image), '-initrd', str(ramdisk), '-append',
        'console=ttyS0 rdinit=/init panic=-1 loglevel=6', '-display', 'none',
        '-serial', 'stdio', '-monitor', 'none', '-no-reboot', '-vga', 'none',
        '-nic', 'none']
    run(command, vm_log, timeout=60)
    log = vm_log.read_text()
    diagnostics = [line for line in log.splitlines()
                   if re.search(r'WARNING:|BUG:|Call Trace:|Kernel panic', line)]
    passed = ('STOCK_AUTH_RESULT=pass' in log and
              'STOCK_REGISTRY_RESULT=pass' in log and not diagnostics and
              before == sha(image))
    report = dict(scope='Virtual DRM device, real master ioctls, no GPU passthrough',
        kernel=args.kernel, kernel_image=str(image), kernel_sha256=before,
        kernel_image_unchanged=before == sha(image), passed=passed,
        kernel_recompiled=False, host_modules_loaded=False,
        physical_switch_tested=False, sources=source_hashes,
        modules={name:sha(cache/name) for name in
                 ['optimus_registry.ko', 'optimus_authority_probe.ko']},
        diagnostics=diagnostics, command=command)
    Path(str(prefix) + '.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({key:report[key] for key in
                     ['kernel', 'passed', 'kernel_image_unchanged', 'diagnostics']}))
    if not passed:
        raise SystemExit(1)

if __name__ == '__main__':
    main()
