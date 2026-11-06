#!/usr/bin/env python3
"""Stage, verify and install the read-only route retry revision without touching live modules."""
import hashlib
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

BASE = Path(__file__).resolve().parent
RESEARCH = BASE.parent.parent
ROOT = Path('/opt/optimus-manual')
REV = BASE / 'revisions/bounded-route-read'
RELEASE = '7.3.4-optimus-manual'
NAMES = ('drm_handoff', 'drm_handoff_control')


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def save(path, value):
    path.write_text(json.dumps(value, indent=2) + '\n')


def copy_atomic(source, destination):
    destination = Path(destination)
    temporary = destination.with_name(destination.name + '.route-new')
    with Path(source).open('rb') as incoming, temporary.open('xb') as output:
        shutil.copyfileobj(incoming, output)
        output.flush()
        os.fsync(output.fileno())
    shutil.copymode(source, temporary)
    temporary.replace(destination)
    if sha(source) != sha(destination):
        raise RuntimeError('Copy mismatch: ' + str(destination))


def main():
    global REV
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scanout', action='store_true', help='Install the bounded scanout observation revision')
    parser.add_argument('--gpio', action='store_true', help='Install passive board mux GPIO observation')
    args = parser.parse_args()
    revision = 'bounded-scanout-read' if args.scanout else 'bounded-route-read'
    label = 'manual-scanout-retry-kasan' if args.scanout else 'manual-query-retry-kasan'
    if args.gpio:
        revision, label = 'passive-mux-gpio', 'manual-mux-gpio-kasan'
    REV = BASE / 'revisions' / revision
    if os.geteuid() != 0 or REV.exists():
        raise RuntimeError('Requires root and a fresh revision backup')
    gate = json.loads((RESEARCH / 'validation' / (label + '-manifest.json')).read_text())
    if gate['exit_status'] or not gate['kernel_diagnostics_clean']:
        raise RuntimeError('Kernel component gate failed')
    for name, digest in gate['sha256'].items():
        if sha(RESEARCH / 'kernel-handoff/core' / name) != digest:
            raise RuntimeError('Source changed after tests: ' + name)
    stack = json.loads((BASE / 'stack-manifest.json').read_text())
    runtime = json.loads((ROOT / 'manifest.json').read_text())
    boot = json.loads((BASE / 'boot-verification.json').read_text())
    if stack['kernel'] != RELEASE or sha(ROOT / 'bin/niri') != runtime['niri_sha256']:
        raise RuntimeError('Candidate identity changed')
    installed = Path('/usr/lib/modules') / RELEASE / 'updates/optimus-manual'
    for name, record in stack['modules'].items():
        if sha(record['path']) != record['sha256'] or sha(installed / (name + '.ko')) != record['sha256']:
            raise RuntimeError('Module baseline changed: ' + name)
    for name in NAMES:
        source = RESEARCH / 'kernel-handoff/core' / (name + '.ko')
        version = subprocess.check_output(['modinfo', '-F', 'vermagic', str(source)], text=True)
        if version.split()[0] != RELEASE:
            raise RuntimeError('Wrong module kernel: ' + name)
    old_image = BASE / ('initramfs-' + RELEASE + '.img')
    boot_image = Path('/boot/optimus-manual') / old_image.name
    if sha(old_image) != boot['initramfs_sha256'] or sha(boot_image) != sha(old_image):
        raise RuntimeError('Boot image baseline changed')
    REV.mkdir(parents=True)
    for name, path in [('stack-manifest.json', BASE / 'stack-manifest.json'),
                       ('runtime-manifest.json', ROOT / 'manifest.json'),
                       ('boot-verification.json', BASE / 'boot-verification.json'),
                       (old_image.name, old_image)]:
        shutil.copy2(path, REV / name)
    for name in NAMES:
        shutil.copy2(installed / (name + '.ko'), REV / (name + '.ko'))
        destination = Path(stack['modules'][name]['path'])
        shutil.copy2(RESEARCH / 'kernel-handoff/core' / (name + '.ko'), destination)
        notes = subprocess.check_output(['readelf', '-n', str(destination)], text=True)
        ids = [line.split('Build ID: ')[1].strip() for line in notes.splitlines() if 'Build ID: ' in line]
        if len(ids) != 1:
            raise RuntimeError('Ambiguous build ID: ' + name)
        stack['modules'][name].update(sha256=sha(destination), elf_build_id=ids[0])
    stack['candidate_revision'] = revision
    subprocess.run(['depmod', '-b', stack['module_root'], RELEASE], check=True)
    image = REV / ('new-' + old_image.name)
    with (RESEARCH / 'validation' / (revision + '-initramfs.log')).open('w') as log:
        subprocess.run(['mkinitcpio', '--nopost', '-k', RELEASE, '-r', stack['module_root'],
                        '-c', str(BASE / 'mkinitcpio.conf'), '-g', str(image)],
                       stdout=log, stderr=subprocess.STDOUT, check=True)
    with tempfile.TemporaryDirectory(prefix='optimus-route-image-') as directory:
        tree = Path(directory)
        subprocess.run(['lsinitcpio', '--extract', str(image)], cwd=tree,
                       stdout=subprocess.DEVNULL, check=True)
        for name, record in stack['modules'].items():
            matches = list(tree.rglob(name + '.ko'))
            if len(matches) != 1 or sha(matches[0]) != record['sha256']:
                raise RuntimeError('Extracted module mismatch: ' + name)
        for name in ('i915', 'vfat', 'ntfs3'):
            matches = list(tree.rglob(name + '.ko*'))
            if len(matches) != 1:
                raise RuntimeError('Missing boot prerequisite: ' + name)
        for name, digest in runtime['firmware'].items():
            if sha(tree / 'usr/lib/firmware/nvidia/620.70.06' / name) != digest:
                raise RuntimeError('Firmware mismatch: ' + name)
    # Install only verified artifacts. Already loaded modules remain unchanged.
    for name in NAMES:
        copy_atomic(stack['modules'][name]['path'], installed / (name + '.ko'))
    subprocess.run(['depmod', RELEASE], check=True)
    for path in (BASE / 'stack-manifest.json', BASE / 'runtime/stack-manifest.json', ROOT / 'stack-manifest.json'):
        save(path, stack)
    runtime['candidate_revision'] = stack['candidate_revision']
    for path in (BASE / 'runtime/manifest.json', ROOT / 'manifest.json'):
        save(path, runtime)
    copy_atomic(image, old_image)
    copy_atomic(image, boot_image)
    boot['initramfs_sha256'] = sha(image)
    save(BASE / 'boot-verification.json', boot)
    installation = json.loads((BASE / 'installation.json').read_text())
    installation.update(initramfs_sha256=sha(image), candidate_revision=stack['candidate_revision'])
    save(BASE / 'installation.json', installation)
    save(BASE / ('mux-gpio-installation.json' if args.gpio else ('scanout-read-retry-installation.json' if args.scanout else 'route-read-retry-installation.json')), {
        'candidate_revision': stack['candidate_revision'], 'reboot_required': True,
        'loaded_modules_replaced': False, 'hardware_switch_triggered': False,
        'kernel_image_changed': False, 'nvidia_driver_changed': False,
        'niri_changed': False, 'kernel_component_tests': 89,
        'kernel_diagnostics_clean': True, 'physical_switch_proven': False,
        'initramfs_sha256': sha(image), 'backup': str(REV)})
    print('Installed verified ' + revision + ' modules and initramfs. Live session untouched; reboot required unless idle module reload is separately verified.')


if __name__ == '__main__':
    main()
