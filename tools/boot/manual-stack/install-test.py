#!/usr/bin/env python3
"""Check or add a versioned test kernel, complete module tree and niri session."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

BASE = Path(__file__).resolve().parent
RELEASE = '7.3.4-optimus-manual'
RUNTIME_DEST = Path('/opt/optimus-manual')
MODULE_DEST = Path('/usr/lib/modules') / RELEASE
BOOT_DEST = Path('/boot/optimus-manual')
DESKTOP = Path('/usr/share/wayland-sessions/niri-optimus-manual.desktop')
ENTRY = Path('/boot/grub/optimus-manual.cfg')
CUSTOM = Path('/boot/grub/custom.cfg')
SOURCE_LINE = 'source ${config_directory}/optimus-manual.cfg'

def sha(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()

def module_id(path):
    with tempfile.TemporaryDirectory(prefix='manual-module-note-') as directory:
        module = Path(directory) / 'i915.ko'
        with module.open('wb') as output:
            subprocess.run(['zstd', '-q', '-d', '-c', str(path)], stdout=output, check=True)
        notes = subprocess.check_output(['readelf', '-n', str(module)], text=True)
    matches = re.findall(r'Build ID: ([0-9a-f]+)', notes)
    if len(matches) != 1:
        raise RuntimeError('Missing i915 build ID')
    return matches[0]

def check():
    stack = json.loads((BASE / 'stack-manifest.json').read_text())
    boot = json.loads((BASE / 'boot-verification.json').read_text())
    runtime = BASE / 'runtime'
    manifest = json.loads((runtime / 'manifest.json').read_text())
    if stack['kernel'] != RELEASE or boot['kernel'] != RELEASE or manifest['kernel'] != RELEASE:
        raise RuntimeError('Mixed kernel versions')
    for path, digest in [(BASE / ('vmlinuz-' + RELEASE), boot['kernel_sha256']),
                         (Path(boot['image']), boot['initramfs_sha256']),
                         (runtime / 'bin/niri', manifest['niri_sha256'])]:
        if sha(path) != digest:
            raise RuntimeError('Artifact changed: ' + str(path))
    for name, entry in stack['modules'].items():
        if sha(Path(entry['path'])) != entry['sha256']:
            raise RuntimeError('Module changed: ' + name)
    modules = Path(stack['module_root']) / 'lib/modules' / RELEASE
    dependencies = (modules / 'modules.dep').read_text().splitlines()
    if len(dependencies) < 1000:
        raise RuntimeError('Complete root module tree is missing')
    for row in dependencies:
        for name in row.replace(':', ' ').split():
            if not (modules / name).is_file():
                raise RuntimeError('Missing module dependency: ' + name)
    root_uuid = subprocess.check_output(['findmnt', '-n', '-o', 'UUID', '/'], text=True).strip()
    layout = subprocess.check_output(['findmnt', '-n', '-o', 'TARGET,UUID', '-T', '/boot/grub/grub.cfg'], text=True).split()
    if layout != ['/', root_uuid] or not re.fullmatch(r'[0-9a-f-]+', root_uuid):
        raise RuntimeError('Boot filesystem differs from the staged GRUB layout')
    grub = Path('/boot/grub/grub.cfg').read_text()
    if 'source ${config_directory}/custom.cfg' not in grub:
        raise RuntimeError('GRUB does not source custom.cfg')
    for name, digest in manifest['firmware'].items():
        if sha(Path('/usr/lib/firmware/nvidia/620.70.06') / name) != digest:
            raise RuntimeError('Pinned firmware changed: ' + name)
    i915 = Path(subprocess.check_output(['modinfo', '-b', stack['module_root'], '-k', RELEASE,
        '-F', 'filename', 'i915'], text=True).strip())
    if subprocess.check_output(['modinfo', '-F', 'vermagic', str(i915)], text=True).split()[0] != RELEASE:
        raise RuntimeError('Wrong i915 module version')
    manifest['kernel_modules'] = {'i915': {'elf_build_id': module_id(i915)}}
    (runtime / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    entry = f'''menuentry 'Arch Linux - Optimus manual test ({RELEASE})' --class arch --class gnu-linux --class os --id optimus-manual {{
    load_video
    set gfxpayload=keep
    insmod gzio
    insmod part_gpt
    insmod ext2
    search --no-floppy --fs-uuid --set=root {root_uuid}
    linux /boot/optimus-manual/vmlinuz-{RELEASE} root=UUID={root_uuid} rw nvidia_drm.modeset=1 nvidia_drm.vblank=1 clearcpuid=umip mem_sleep_default=deep acpi=force drm.debug=0x2
    initrd /boot/intel-ucode.img /boot/optimus-manual/initramfs-{RELEASE}.img
}}
'''
    if not Path('/boot/intel-ucode.img').is_file():
        raise RuntimeError('Intel microcode image is missing')
    (BASE / 'manual-entry.cfg').write_text(entry)
    subprocess.run(['grub-script-check', str(BASE / 'manual-entry.cfg')], check=True)
    subprocess.run(['runuser', '-u', 'nirusaki', '--', str(runtime / 'bin/niri'),
        'validate', '--config', '/home/nirusaki/.config/niri/config.kdl'], check=True)
    return stack, boot, modules, runtime

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--install', action='store_true')
    args = parser.parse_args()
    stack, boot, modules, runtime = check()
    if not args.install:
        print('PASS: complete module dependencies, artifact hashes, firmware, user config and GRUB syntax.')
        print('Install adds one boot entry and one separate niri session; no boot default changes.')
        return
    if os.geteuid() != 0:
        raise RuntimeError('Installation requires root')
    for path in [RUNTIME_DEST, MODULE_DEST, BOOT_DEST, DESKTOP, ENTRY]:
        if path.exists() or path.is_symlink():
            raise RuntimeError('Destination exists; inspect before installation: ' + str(path))
    before = CUSTOM.read_bytes() if CUSTOM.exists() else b''
    if SOURCE_LINE.encode() in before:
        raise RuntimeError('Manual source line already exists')
    backup = BASE / 'custom.cfg.before-manual'
    if backup.exists():
        raise RuntimeError('A prior installation backup exists; inspect it first')
    backup.write_bytes(before)
    created = []
    changed_custom = False
    try:
        shutil.copytree(modules, MODULE_DEST, symlinks=True,
            ignore=shutil.ignore_patterns('build', 'source'))
        created.append(MODULE_DEST)
        subprocess.run(['depmod', RELEASE], check=True)
        for name, record in stack['modules'].items():
            installed = Path(subprocess.check_output(['modinfo', '-k', RELEASE, '-F', 'filename', name], text=True).strip())
            if sha(installed) != record['sha256']:
                raise RuntimeError('Installed module mismatch: ' + name)
        shutil.copytree(runtime, RUNTIME_DEST, symlinks=True)
        created.append(RUNTIME_DEST)
        BOOT_DEST.mkdir()
        created.append(BOOT_DEST)
        shutil.copy2(BASE / ('vmlinuz-' + RELEASE), BOOT_DEST)
        shutil.copy2(Path(boot['image']), BOOT_DEST)
        if sha(BOOT_DEST / ('vmlinuz-' + RELEASE)) != boot['kernel_sha256'] or sha(BOOT_DEST / ('initramfs-' + RELEASE + '.img')) != boot['initramfs_sha256']:
            raise RuntimeError('Installed boot artifact mismatch')
        ENTRY.write_bytes((BASE / 'manual-entry.cfg').read_bytes())
        created.append(ENTRY)
        DESKTOP.write_text('[Desktop Entry]\nName=Niri (Optimus manual test)\nComment=Experimental manual Intel/NVIDIA panel handoff\nExec=/opt/optimus-manual/session\nType=Application\nDesktopNames=niri\n')
        created.append(DESKTOP)
        if CUSTOM.read_bytes() != before:
            raise RuntimeError('custom.cfg changed concurrently')
        replacement = CUSTOM.with_name('custom.cfg.optimus-tmp')
        replacement.write_bytes(before + b'\n' + SOURCE_LINE.encode() + b'\n')
        replacement.replace(CUSTOM)
        changed_custom = True
        subprocess.run(['grub-script-check', str(CUSTOM)], check=True)
        result = {'kernel': RELEASE, 'boot_entry': 'optimus-manual',
            'session': 'Niri (Optimus manual test)', 'kernel_sha256': boot['kernel_sha256'],
            'initramfs_sha256': boot['initramfs_sha256'], 'runtime': str(RUNTIME_DEST),
            'module_tree': str(MODULE_DEST), 'custom_before_sha256': hashlib.sha256(before).hexdigest(),
            'custom_after_sha256': sha(CUSTOM), 'boot_default_changed': False,
            'booted_or_physically_validated': False}
        (BASE / 'installation.json').write_text(json.dumps(result, indent=2) + '\n')
    except BaseException:
        if changed_custom:
            CUSTOM.write_bytes(before)
        for path in reversed(created):
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink(missing_ok=True)
        raise
    print('Installed versioned manual-test boot entry, complete module tree and separate niri session.')
    print('No reboot was performed. Physical switching is still unverified.')

if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error))
