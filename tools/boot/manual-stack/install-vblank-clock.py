#!/usr/bin/env python3
"""Install the extracted and verified clock-domain candidate for the next boot."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

BASE = Path(__file__).resolve().parent
ROOT = Path('/opt/optimus-manual')
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--revision', default='vblank-clock-domain',
                    choices=('vblank-clock-domain', 'reverse-source-power', 'reverse-source-wake', 'switch-admission-retry', 'phase-admission-retry'))
parser.add_argument('--module', default='nvidia-drm', choices=('nvidia-drm', 'nvidia-modeset', 'drm_handoff'))
args = parser.parse_args()
REV = BASE / 'revisions' / args.revision
MODULE = args.module
RELEASE = '7.3.4-optimus-manual'

def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def replace(source, destination):
    temporary = destination.with_name(destination.name + '.clock-new')
    shutil.copy2(source, temporary)
    with temporary.open('rb') as stream:
        os.fsync(stream.fileno())
    temporary.replace(destination)
    assert sha(source) == sha(destination)

def main():
    verified = json.loads((REV / 'image-verification.json').read_text())
    image = Path(verified['image'])
    module = REV / (MODULE + '.ko')
    assert verified['modules_and_firmware_verified']
    assert sha(image) == verified['sha256']
    assert sha(module) == verified.get('module_sha256', verified.get('nvidia_drm_sha256'))
    stack = json.loads((BASE / 'stack-manifest.json').read_text())
    boot = json.loads((BASE / 'boot-verification.json').read_text())
    assert stack['kernel'] == RELEASE == boot['kernel']
    record = stack['modules'][MODULE]
    staged_module = Path(record['path'])
    installed_module = Path('/usr/lib/modules') / RELEASE / ('updates/optimus-manual/' + MODULE + '.ko')
    old_image = Path(boot['image'])
    installed_image = Path('/boot/optimus-manual/initramfs-' + RELEASE + '.img')
    assert sha(staged_module) == sha(installed_module) == record['sha256']
    assert sha(old_image) == sha(installed_image) == boot['initramfs_sha256']

    notes = subprocess.check_output(['readelf', '-n', str(module)], text=True)
    ids = [line.split('Build ID: ')[1].strip() for line in notes.splitlines() if 'Build ID: ' in line]
    assert len(ids) == 1
    record.update(sha256=sha(module), elf_build_id=ids[0])
    stack['candidate_revision'] = args.revision
    boot['initramfs_sha256'] = sha(image)
    changes = {staged_module: module, installed_module: module,
               old_image: image, installed_image: image}
    for index, path in enumerate((BASE / 'stack-manifest.json', BASE / 'runtime/stack-manifest.json', ROOT / 'stack-manifest.json')):
        assert json.loads(path.read_text())['modules'][MODULE]['sha256'] != record['sha256']
        source = REV / ('candidate-stack-' + str(index) + '.json')
        source.write_text(json.dumps(stack, indent=2) + '\n')
        changes[path] = source
    source = REV / 'candidate-boot.json'
    source.write_text(json.dumps(boot, indent=2) + '\n')
    changes[BASE / 'boot-verification.json'] = source
    installation_path = BASE / 'installation.json'
    installation = json.loads(installation_path.read_text())
    installation.update(initramfs_sha256=sha(image), candidate_revision=args.revision)
    source = REV / 'candidate-installation.json'
    source.write_text(json.dumps(installation, indent=2) + '\n')
    changes[installation_path] = source

    backup = REV / 'installation-backup'
    backup.mkdir()
    rollback = {}
    for index, target in enumerate(changes):
        saved = backup / str(index)
        shutil.copy2(target, saved)
        rollback[str(target)] = str(saved)
    (backup / 'rollback.json').write_text(json.dumps(rollback, indent=2) + '\n')
    try:
        for target, source in changes.items():
            replace(source, target)
        subprocess.run(['depmod', '-b', stack['module_root'], RELEASE], check=True)
        subprocess.run(['depmod', RELEASE], check=True)
    except BaseException:
        for target, saved in rollback.items():
            replace(Path(saved), Path(target))
        subprocess.run(['depmod', '-b', stack['module_root'], RELEASE], check=True)
        subprocess.run(['depmod', RELEASE], check=True)
        raise
    report = dict(verified, installed=True, reboot_required=True,
                  live_driver_replaced=False, backup=str(backup))
    (BASE / (args.revision + '-installation.json')).write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))

if __name__ == '__main__':
    main()
