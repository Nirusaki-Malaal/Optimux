#!/usr/bin/env python3
"""Install the verified console-isolation/recovery revision without restarting the live session."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

BASE = Path(__file__).resolve().parent
ROOT = Path('/opt/optimus-manual')
REV = BASE / 'revisions/fbdev-publication-guard'
RELEASE = '7.3.4-optimus-manual'

def sha(path):
    with Path(path).open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()

def copy_atomic(source, destination):
    destination = Path(destination)
    temporary = destination.with_name(destination.name + '.recovery-new')
    with Path(source).open('rb') as incoming, temporary.open('xb') as output:
        shutil.copyfileobj(incoming, output)
        output.flush()
        os.fsync(output.fileno())
    shutil.copymode(source, temporary)
    temporary.replace(destination)
    if sha(source) != sha(destination):
        raise RuntimeError('Installed copy mismatch: ' + str(destination))

def main():
    if os.geteuid() != 0:
        raise RuntimeError('Versioned test installation requires root')
    if (BASE / 'visible-recovery-installation.json').exists():
        raise RuntimeError('Recovery revision already installed; inspect it first')
    stack = json.loads((BASE / 'stack-manifest.json').read_text())
    original = json.loads((REV / 'stack-manifest.json').read_text())
    image = json.loads((BASE / 'boot-verification.json').read_text())
    runtime = json.loads((BASE / 'runtime/manifest.json').read_text())
    kernel_gate = json.loads((BASE.parent.parent / 'validation/manual-visible-recovery-kasan-manifest.json').read_text())
    if kernel_gate['exit_status'] != 0 or not kernel_gate['kernel_diagnostics_clean']:
        raise RuntimeError('Kernel component gate failed')
    if image['kernel'] != RELEASE or stack['kernel'] != RELEASE:
        raise RuntimeError('Kernel release mismatch')
    for row in stack['modules'].values():
        if sha(row['path']) != row['sha256']:
            raise RuntimeError('Staged module changed')
    if sha(BASE / 'runtime/bin/niri') != runtime['niri_sha256']:
        raise RuntimeError('Staged compositor changed')
    if sha(image['image']) != image['initramfs_sha256']:
        raise RuntimeError('Staged initramfs changed')
    if sha(ROOT / 'bin/niri') != json.loads((REV / 'runtime-manifest.previous.json').read_text())['niri_sha256']:
        raise RuntimeError('Installed previous compositor changed')
    entry = Path('/boot/grub/optimus-manual.cfg')
    if entry.read_bytes() != (REV / 'grub.previous.cfg').read_bytes():
        raise RuntimeError('Installed boot entry changed concurrently')
    for name in ('nvidia-drm', 'drm_handoff', 'drm_handoff_control'):
        destination = Path('/usr/lib/modules') / RELEASE / 'updates/optimus-manual' / (name + '.ko')
        if sha(destination) != original['modules'][name]['sha256']:
            raise RuntimeError('Previous installed module changed: ' + name)
    backup = ROOT / 'backup/visible-recovery'
    backup.mkdir()
    for filename in ('manifest.json', 'stack-manifest.json', 'bin/switch-test'):
        target = backup / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / filename, target)
    for name in ('nvidia-drm', 'drm_handoff', 'drm_handoff_control'):
        destination = Path('/usr/lib/modules') / RELEASE / 'updates/optimus-manual' / (name + '.ko')
        copy_atomic(stack['modules'][name]['path'], destination)
    subprocess.run(['depmod', RELEASE], check=True)
    for filename in ('bin/niri', 'bin/switch-test', 'manifest.json', 'stack-manifest.json'):
        copy_atomic(BASE / 'runtime' / filename, ROOT / filename)
    copy_atomic(image['image'], Path('/boot/optimus-manual') / Path(image['image']).name)
    candidate = BASE / 'manual-entry.cfg'
    before = entry.read_text()
    after = before.replace('nvidia_drm.vblank=1', 'nvidia_drm.vblank=1 nvidia_drm.fbdev=0')
    if after == before or after.count('nvidia_drm.fbdev=0') != 1:
        raise RuntimeError('Could not configure explicit NVIDIA console isolation')
    candidate.write_text(after)
    subprocess.run(['grub-script-check', str(candidate)], check=True)
    copy_atomic(candidate, entry)
    installation = json.loads((BASE / 'installation.json').read_text())
    installation['initramfs_sha256'] = image['initramfs_sha256']
    installation['candidate_revision'] = 'fbdev-publication-and-visible-recovery'
    (BASE / 'installation.json').write_text(json.dumps(installation, indent=2) + '\n')
    report = {'candidate_revision': installation['candidate_revision'],
        'kernel': RELEASE, 'niri_sha256': runtime['niri_sha256'],
        'initramfs_sha256': image['initramfs_sha256'],
        'kernel_component_tests': 89, 'kernel_diagnostics_clean': True,
        'loaded_modules_replaced': False, 'reboot_required': True,
        'physical_successes': 0, 'physical_failures_observed': 1,
        'physical_recovery_verified': False, 'nvidia_fbdev_disabled_in_test_entry': True}
    (BASE / 'visible-recovery-installation.json').write_text(json.dumps(report, indent=2) + '\n')
    print('Installed revised test modules, compositor, helper and initramfs. Reboot the manual-test entry before testing.')

if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error))
