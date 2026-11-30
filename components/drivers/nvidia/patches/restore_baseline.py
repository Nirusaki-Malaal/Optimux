#!/usr/bin/env python3
"""Restore pinned upstream preimages removed by the installed DKMS update.

Downloads are accepted only when they match the already recorded SHA-256
preimage. This cache is for patch verification, not a replacement build tree.
"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parent
CACHE = ROOT.parent / 'nvidia-source-baseline/620.70.06'
MANIFEST = json.loads((ROOT / 'source-manifest.json').read_text())

def restore(row):
    name, entry = row
    expected = entry['before_sha256']
    if expected is None:
        return None
    relative = Path(name)
    if relative.is_absolute() or '..' in relative.parts:
        raise ValueError('Invalid source path')
    target = CACHE / relative
    url = 'https://raw.githubusercontent.com/NVIDIA/open-gpu-kernel-modules/620.70.06/' + name
    if target.exists():
        raw = target.read_bytes()
    else:
        with urllib.request.urlopen(url, timeout=45) as response:
            raw = response.read()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError('Pinned preimage mismatch: ' + name)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)
    return {'path': name, 'url': url, 'sha256': expected}

def main():
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = [entry for entry in pool.map(restore, MANIFEST.items()) if entry]
    (CACHE / 'provenance.json').write_text(json.dumps(results, indent=2) + '\n')
    print(f'Restored and hash-verified {len(results)} pinned 620.70.06 preimages.')

if __name__ == '__main__':
    main()
