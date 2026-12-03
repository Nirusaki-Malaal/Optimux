#!/usr/bin/env python3
"""Apply the pinned KWin bridge without installing or starting a compositor."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent


def command(args, directory=None):
    return subprocess.check_output(args, cwd=directory, text=True).strip()


def prepare(source, output, tag=None):
    recipe = json.loads((ROOT/'recipe/manifest.json').read_text())
    record = recipe['sources']['kwin']
    if tag is not None:
        selected = next((base for base in [record, *record.get('compatible_bases', [])] if base['tag'] == tag), None)
        if selected is None:
            raise ValueError('Unsupported KWin source tag: '+tag)
        record = dict(record, **selected)
    patch = ROOT/'recipe'/record['patch']
    if hashlib.sha256(patch.read_bytes()).hexdigest() != record['patch_sha256']:
        raise ValueError('Patch checksum mismatch')
    if output.exists():
        raise ValueError('Output already exists')
    command(['git', 'clone', '--shared', '--no-checkout', str(source), str(output)])
    command(['git', 'checkout', '--detach', record['base_commit']], output)
    command(['git', 'apply', '--check', '--index', str(patch)], output)
    command(['git', 'apply', '--index', str(patch)], output)
    tree = command(['git', 'write-tree'], output)
    if tree != record['patched_tree']:
        raise ValueError('Patched KWin source tree differs from the recipe')
    return dict(recipe=recipe['id'], tag=record['tag'], tree=tree, native_handoff=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--tag', help='Reviewed source tag; defaults to the primary recipe')
    args = parser.parse_args()
    print(json.dumps(prepare(args.source, args.output, args.tag)))
