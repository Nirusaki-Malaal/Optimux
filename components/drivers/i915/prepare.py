#!/usr/bin/env python3
"""Apply the pinned i915 module overlay to an isolated upstream source tree."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil

HERE = Path(__file__).resolve().parent
SHARED = HERE.parents[1]/'kernel/handoff/stock-kernel'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare(root, sdk, manifest=None, overlays=None):
    root, sdk = Path(root).resolve(), Path(sdk).resolve()
    record = json.loads((HERE/'source-manifest.json').read_text()) if manifest is None else manifest
    overlays = HERE/'overrides' if overlays is None else Path(overlays)
    version = '.'.join(re.search(r'^'+key+r'\s*=\s*(\d+)\s*$', (root/'Makefile').read_text(), re.M).group(1)
                       for key in ('VERSION','PATCHLEVEL','SUBLEVEL'))
    if version != record['kernel_version']:
        raise ValueError('Unsupported i915 source version: '+version)
    receipt = root/'optimux-i915-port.json'
    if receipt.exists():
        raise ValueError('i915 overlay already prepared')
    directory = root/'drivers/gpu/drm/i915'
    changes = {}
    for name, item in record['files'].items():
        relative = Path(name)
        if relative.is_absolute() or '..' in relative.parts:
            raise ValueError('Invalid overlay path')
        target = directory/relative
        source = (sdk/'stock-compat.h' if name == 'optimux-stock-compat.h' else SHARED/name) if item['source'] == 'sdk' else overlays/name
        if target.is_symlink() or not target.resolve().is_relative_to(directory.resolve()):
            raise ValueError('Unsafe source path: '+name)
        before = sha(target) if target.exists() else None
        if before != item['before_sha256'] or sha(source) != item['sha256']:
            raise ValueError('Source or overlay checksum mismatch: '+name)
        changes[name] = (source, target, before, item['sha256'])
    for source, target, _, _ in changes.values():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    receipt.write_text(json.dumps(dict(schema=1,kernel_version=version,
        source_changes={name:dict(before=value[2],after=value[3]) for name,value in changes.items()},
        kernel_image_built=False,module_built=False,installed=False),indent=2)+'\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('--sdk',type=Path,required=True)
    args = parser.parse_args()
    prepare(args.source,args.sdk)
