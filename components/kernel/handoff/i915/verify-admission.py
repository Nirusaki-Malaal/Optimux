#!/usr/bin/env python3
"""Verify the i915 admission follow-up against the pinned Linux archive."""
import argparse
import difflib
import hashlib
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile

root = Path(__file__).resolve().parents[1]
source = Path((root / 'source-path.txt').read_text().strip())
archive = root / 'downloads/linux-7.3.4.tar.xz'
patch = root / 'patches/0005-i915-guarded-atomic-publication.patch'
manifest = root / 'patches/i915-atomic-publication-manifest.json'
paths = ['drivers/gpu/drm/i915/display/intel_display.c',
         'drivers/gpu/drm/i915/display/intel_display.h']
p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--package', action='store_true')
args = p.parse_args()

def sha(data):
    return hashlib.sha256(data).hexdigest()

with archive.open('rb') as input_file:
    assert hashlib.file_digest(input_file, 'sha256').hexdigest() == json.loads(
        (root / 'source-verification.json').read_text())['sha256']
preimages = {}
with tarfile.open(archive, 'r|xz') as tar:
    for member in tar:
        name = member.name.removeprefix('linux-7.3.4/')
        if name in paths:
            preimages[name] = tar.extractfile(member).read()
            if len(preimages) == len(paths):
                break
assert set(preimages) == set(paths)
current = {name: (source / name).read_bytes() for name in paths}
hashes = {name: {'before_sha256': sha(preimages[name]), 'after_sha256': sha(current[name])}
          for name in paths}
if args.package:
    if patch.exists() or manifest.exists():
        raise SystemExit('Refusing to overwrite staged patch or manifest')
    diff = []
    for name in paths:
        assert preimages[name] != current[name], name
        diff += [f'diff --git a/{name} b/{name}\n']
        diff.extend(difflib.unified_diff(preimages[name].decode().splitlines(True),
                                        current[name].decode().splitlines(True),
                                        'a/'+name, 'b/'+name))
    patch.write_text(''.join(diff))
    manifest.write_text(json.dumps(hashes, indent=2)+'\n')
assert hashes == json.loads(manifest.read_text())
with tempfile.TemporaryDirectory(prefix='i915-admission-verify-') as tmp:
    cwd = Path(tmp)
    for name in paths:
        item = cwd / name
        item.parent.mkdir(parents=True, exist_ok=True)
        item.write_bytes(preimages[name])
    subprocess.run(['git', 'apply', '--check', str(patch)], cwd=cwd, check=True)
    subprocess.run(['git', 'apply', str(patch)], cwd=cwd, check=True)
    for name in paths:
        assert (cwd / name).read_bytes() == current[name], name
print('PASS: i915 publication patch matches the verified baseline and current driver bytes')
