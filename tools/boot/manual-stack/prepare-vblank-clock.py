#!/usr/bin/env python3
"""Prepare a clock-corrected initramfs from the existing verified module tree."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

BASE = Path(__file__).resolve().parent
PROJECT = BASE.parent.parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--revision', default='vblank-clock-domain',
                    choices=('vblank-clock-domain', 'reverse-source-power', 'reverse-source-wake', 'switch-admission-retry', 'phase-admission-retry'))
parser.add_argument('--module', default='nvidia-drm', choices=('nvidia-drm', 'nvidia-modeset', 'drm_handoff'))
args = parser.parse_args()
REV = BASE / 'revisions' / args.revision
MODULE = args.module
RELEASE = '7.3.4-optimus-manual'

def sha(path):
    with Path(path).open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()

def main():
    stack = json.loads((BASE / 'stack-manifest.json').read_text())
    runtime = json.loads((BASE / 'runtime/manifest.json').read_text())
    candidate = REV / (MODULE + '.ko')
    recorded = json.loads((PROJECT / 'validation' / ('nvidia-vblank-clock-candidate.json' if args.revision == 'vblank-clock-domain' else args.revision + '-candidate.json')).read_text())
    assert sha(candidate) == recorded['sha256']
    assert subprocess.check_output(
        ['modinfo', '-F', 'vermagic', str(candidate)], text=True).split()[0] == RELEASE
    for record in stack['modules'].values():
        assert sha(record['path']) == record['sha256'], record['path']
    original = Path(stack['modules'][MODULE]['path'])
    backup = REV / ('original-' + MODULE + '.ko')
    if backup.exists():
        assert sha(backup) == sha(original), 'Previous preparation has changed the baseline'
    else:
        shutil.copy2(original, backup)
    image = REV / ('initramfs-' + RELEASE + '-' + args.revision + '.img')
    module_root = stack['module_root']
    try:
        shutil.copy2(candidate, original)
        subprocess.run(['depmod', '-b', module_root, RELEASE], check=True)
        with (PROJECT / 'validation/vblank-clock-initramfs.log').open('w') as log:
            subprocess.run([
                'mkinitcpio', '--nopost', '-k', RELEASE, '-r', module_root,
                '-c', str(BASE / 'predator-rust/mkinitcpio.conf'), '-g', str(image),
            ], stdout=log, stderr=subprocess.STDOUT, check=True)
    finally:
        shutil.copy2(backup, original)
        subprocess.run(['depmod', '-b', module_root, RELEASE], check=True)

    with tempfile.TemporaryDirectory(prefix='optimus-clock-image-') as directory:
        tree = Path(directory)
        subprocess.run(['lsinitcpio', '--extract', str(image)], cwd=tree,
                       stdout=subprocess.DEVNULL, check=True)
        for name, record in stack['modules'].items():
            matches = list(tree.rglob(name + '.ko'))
            expected = sha(candidate) if name == MODULE else record['sha256']
            assert len(matches) == 1 and sha(matches[0]) == expected, name
        for name in ('i915', 'vfat', 'ntfs3', 'predatrix_sense'):
            assert len(list(tree.rglob(name + '.ko*'))) == 1, name
        for name, digest in runtime['firmware'].items():
            assert sha(tree / 'usr/lib/firmware/nvidia/620.70.06' / name) == digest, name
    report = {
        'image': str(image), 'sha256': sha(image),
        'module_name': MODULE, 'module_sha256': sha(candidate),
        'module_tree_restored': sha(original) == stack['modules'][MODULE]['sha256'],
        'modules_and_firmware_verified': True,
        'installed': False, 'hardware_pacing_verified': False,
    }
    (REV / 'image-verification.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))
if __name__ == '__main__':
    main()
