#!/usr/bin/env python3
"""Create and extract-check a versioned manual-test initramfs. No installation."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

BASE = Path(__file__).resolve().parent
RESEARCH = BASE.parent.parent

def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-existing', action='store_true')
    args = parser.parse_args()
    manifest = json.loads((BASE / 'stack-manifest.json').read_text())
    release = manifest['kernel']
    if release != '7.3.4-optimus-manual':
        raise RuntimeError('Unexpected kernel release')
    root = Path(manifest['module_root'])
    kernel = BASE / ('vmlinuz-' + release)
    if sha(kernel) != manifest['kernel_sha256']:
        raise RuntimeError('Staged kernel changed')
    for name, entry in manifest['modules'].items():
        if sha(Path(entry['path'])) != entry['sha256']:
            raise RuntimeError('Staged module changed: ' + name)
    config = BASE / 'mkinitcpio.conf'
    config.write_text(Path('/etc/mkinitcpio.conf').read_text() + '\n' +
        'MODULES=(i915 nvidia nvidia_modeset nvidia_drm nvidia_uvm drm_handoff drm_handoff_control vfat ntfs3)\n')
    image = BASE / ('initramfs-' + release + '.img')
    if args.verify_existing:
        if not image.exists():
            raise RuntimeError('No existing image to verify')
    else:
        if image.exists():
            raise RuntimeError('Image already exists; inspect it before replacing it')
        with (RESEARCH / 'validation/manual-initramfs-build.log').open('w') as log:
            subprocess.run(['mkinitcpio', '--nopost', '-k', release, '-r', str(root),
                '-c', str(config), '-g', str(image)], stdout=log, stderr=subprocess.STDOUT, check=True)
    with tempfile.TemporaryDirectory(prefix='optimus-manual-image-') as directory:
        tree = Path(directory)
        subprocess.run(['lsinitcpio', '--extract', str(image)],
            cwd=tree, stdout=subprocess.DEVNULL, check=True)
        for name, entry in manifest['modules'].items():
            matches = list(tree.rglob(name + '.ko'))
            if len(matches) != 1 or sha(matches[0]) != entry['sha256']:
                raise RuntimeError('Extracted module mismatch: ' + name)
        for name in ('i915', 'vfat', 'ntfs3'):
            matches = [path for path in tree.rglob(name + '.ko*') if path.is_file()]
            if len(matches) != 1:
                raise RuntimeError('Missing boot prerequisite: ' + name)
            version = subprocess.check_output(['modinfo', '-F', 'vermagic', str(matches[0])], text=True)
            if version.split()[0] != release:
                raise RuntimeError('Wrong prerequisite module version: ' + name)
        runtime = json.loads((BASE / 'runtime/manifest.json').read_text())
        for name, digest in runtime['firmware'].items():
            path = tree / 'usr/lib/firmware/nvidia/620.70.06' / name
            if not path.is_file() or sha(path) != digest:
                raise RuntimeError('Missing or mismatched NVIDIA firmware: ' + name)
        if not (root / 'lib/modules'  / release / 'modules.dep').is_file():
            raise RuntimeError('The complete root-filesystem module tree is missing')
    report = {'kernel': release, 'kernel_sha256': manifest['kernel_sha256'],
        'initramfs_sha256': sha(image), 'config_sha256': sha(config),
        'six_handoff_modules_match': True, 'i915_vfat_ntfs3_present': True,
        'module_root': str(root), 'image': str(image), 'installed': False,
        'physical_handoffs': 0}
    (BASE / 'boot-verification.json').write_text(json.dumps(report, indent=2) + '\n')
    print('PASS: versioned kernel/initramfs and complete staged module tree checked; not installed.')

if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error))
