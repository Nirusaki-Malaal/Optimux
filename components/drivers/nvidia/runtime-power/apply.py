#!/usr/bin/env python3
"""Apply the reviewed NVIDIA RTD3 filesystem-context backport."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent


def apply(root):
    patch = HERE / '1512-init-fs.patch'
    provenance = json.loads((HERE / 'upstream.json').read_text())
    version = (root / 'version.mk').read_text().splitlines()[0].split('=', 1)[1].strip()
    superseded = provenance.get('superseded_versions', {}).get(version)
    if superseded:
        source = root / 'kernel-open/nvidia/nv-pci.c'
        if hashlib.sha256(source.read_bytes()).hexdigest() != superseded['nv_pci_sha256']:
            raise ValueError('Unreviewed NVIDIA runtime-power replacement')
        return 'not required: upstream removed sysfs config-file probing'
    if hashlib.sha256(patch.read_bytes()).hexdigest() != provenance['patch_sha256']:
        raise ValueError('RTD3 patch digest mismatch')
    command = ['git', '-C', str(root), 'apply']
    reverse = subprocess.run(command + ['--reverse', '--check', str(patch)], capture_output=True)
    if reverse.returncode == 0:
        return 'already applied'
    subprocess.run(command + ['--check', str(patch)], check=True)
    subprocess.run(command + [str(patch)], check=True)
    return 'applied'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    args = parser.parse_args()
    print(apply(args.source.resolve(strict=True)))
