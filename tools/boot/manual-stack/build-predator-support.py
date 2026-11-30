#!/usr/bin/env python3
"""Stage Predator Sense with the Rust-enabled manual kernel; never load modules."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

BASE = Path(__file__).resolve().parent
PROJECT = BASE.parent.parent
BUILD = PROJECT / 'kernel-handoff/build-cache/manual-kernel'
OUT = BASE / 'predator-rust'
RELEASE = '7.3.4-optimus-manual'
ENV = os.environ.copy()
ENV['PATH'] = '/usr/local/lib/predator-sense:' + str(PROJECT / 'kernel-handoff/build-cache/host-tools/usr/bin') + ':' + ENV['PATH']


def run(args, name):
    with (PROJECT / 'validation' / ('predator-' + name + '.log')).open('w') as log:
        subprocess.run(list(map(str, args)), env=ENV, stdout=log, stderr=subprocess.STDOUT, check=True)


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def identity(path):
    result = subprocess.check_output(['modinfo', '-F', 'vermagic', path], text=True)
    if result.split()[0] != RELEASE:
        raise RuntimeError('Wrong module release: ' + str(path))
    note = subprocess.check_output(['readelf', '-n', path], text=True)
    ids = re.findall(r'Build ID: ([0-9a-f]+)', note)
    if len(ids) != 1:
        raise RuntimeError('Missing module build ID: ' + str(path))
    return {'sha256': sha(path), 'elf_build_id': ids[0], 'path': str(path)}


def main():
    if (OUT / 'stage.json').exists():
        raise RuntimeError('Completed staging directory already exists')
    if 'CONFIG_RUST=y\n' not in (BUILD / '.config').read_text():
        raise RuntimeError('Rust support is disabled')
    if not (BUILD / 'rust/libkernel.rmeta').is_file():
        raise RuntimeError('Rust metadata is missing')
    OUT.mkdir(exist_ok=True)
    source = OUT / 'driver-source'
    shutil.copytree('/usr/src/predatrix_sense-0.6.1', source, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns('*.o', '*.ko', '*.cmd', '.*.cmd'))
    with (BASE / 'predator-split-headers.patch').open('rb') as patch:
        subprocess.run(['patch', '-p1', '--batch'], cwd=source, stdin=patch, check=True)
    run(['make', '-C', source, 'KVER=' + RELEASE, 'KDIR=' + str(BUILD), '-j4'], 'driver-build')
    nv = PROJECT / 'nvidia-driver-work'
    run(['make', '-C', nv, '-j4', 'modules', 'SYSSRC=' + str(PROJECT / 'kernel-handoff/build-cache/linux-7.3.4'),
         'SYSOUT=' + str(BUILD), 'DATE=date -r ' + str(nv / 'version.mk')], 'nvidia-rebuild')
    core = PROJECT / 'kernel-handoff/core'
    run(['make', '-C', BUILD, 'M=' + str(core), 'W=1', '-j4', 'modules'], 'coordinator-rebuild')
    root = OUT / 'module-root'
    run(['make', '-C', BUILD, '-j8', 'INSTALL_MOD_PATH=' + str(root), 'INSTALL_MOD_STRIP=1', 'modules_install'], 'modules-stage')
    tree = root / 'lib/modules' / RELEASE
    updates = tree / 'updates/optimus-manual'
    updates.mkdir(parents=True, exist_ok=True)
    records = {}
    for name in ('nvidia', 'nvidia-modeset', 'nvidia-drm', 'nvidia-uvm', 'drm_handoff', 'drm_handoff_control'):
        origin = (nv / 'kernel-open' if name.startswith('nvidia') else core) / (name + '.ko')
        target = updates / origin.name
        shutil.copy2(origin, target)
        records[name] = identity(target)
    predator = tree / 'updates/dkms/predatrix_sense.ko'
    predator.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source / predator.name, predator)
    records['predatrix_sense'] = identity(predator)
    run(['depmod', '-b', root, RELEASE], 'depmod')
    shutil.copy2(BUILD / 'arch/x86/boot/bzImage', OUT / ('vmlinuz-' + RELEASE))
    shutil.copy2(BUILD / '.config', OUT / 'config')
    manifest = {'kernel': RELEASE, 'modules': records, 'module_root': str(root),
                'kernel_sha256': sha(OUT / ('vmlinuz-' + RELEASE)),
                'config_sha256': sha(OUT / 'config'), 'installed': False,
                'running_kernel_changed': False, 'predator_runtime_verified': False}
    (OUT / 'stage.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print('Staged Rust-enabled kernel and Predator Sense, with rebuilt experimental graphics modules.')


if __name__ == '__main__':
    main()
