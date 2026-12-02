#!/usr/bin/env python3
"""Restore powered-down native MUX links during disconnected-panel detection."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent


def apply(root):
    records = json.loads((HERE/'source-manifest.json').read_text())
    hashes = {name: hashlib.sha256((root/name).read_bytes()).hexdigest() for name in records}
    if all(hashes[name] == row['after'] for name, row in records.items()):
        return 'already applied'
    if not all(hashes[name] == row['before'] for name, row in records.items()):
        raise ValueError('Unreviewed NVIDIA panel-recovery source context')
    patch = HERE/'restore-panel-link.patch'
    command = ['git', '-C', str(root), 'apply']
    subprocess.run(command+['--check', str(patch)], check=True)
    subprocess.run(command+[str(patch)], check=True)
    return 'applied'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    args = parser.parse_args()
    print(apply(args.source.resolve(strict=True)))
