#!/usr/bin/env python3
"""Package or verify the endpoint commit follow-up without rewriting earlier RFCs."""
import argparse
import difflib
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
patches = root / 'patches'
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--package', action='store_true')
args = parser.parse_args()
source = Path((root / 'source-path.txt').read_text().strip())
files = {
    'include/drm/drm_display_handoff.h': 'registry/drm_display_handoff.h',
    'drivers/gpu/drm/drm_display_handoff.c': 'registry/drm_display_handoff.c',
    'drivers/gpu/drm/i915/i915_handoff.c': 'i915/i915_handoff.c',
}
patch = patches / '0006-drm-i915-endpoint-guarded-commit.patch'
manifest = patches / 'endpoint-commit-source-manifest.json'

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

with tempfile.TemporaryDirectory(prefix='verify-drm-commit-') as tmp:
    stage = Path(tmp)
    options = [f'--include={name}' for name in files]

    def apply(path):
        subprocess.run(['git', 'apply', *options, str(path)], cwd=stage, check=True)

    for number in (2, 3, 4):
        (path,) = patches.glob(f'{number:04d}-*.patch')
        apply(path)
    previous = json.loads((patches / 'endpoint-source-manifest.json').read_text())
    previous.update(json.loads((patches / 'i915-publication-source-manifest.json').read_text()))
    successor = patches / '0007-drm-endpoint-switch-submission.patch'
    if successor.exists() and args.package:
        raise SystemExit('Commit and switch follow-ups already exist')
    if successor.exists():
        hashes = json.loads(manifest.read_text())
        for name in files:
            assert digest((stage / name).read_bytes()) == hashes[name]['before_sha256'], name
        apply(patch)
        for name in files:
            assert digest((stage / name).read_bytes()) == hashes[name]['after_sha256'], name
        apply(successor)
        route = patches / '0008-drm-endpoint-route-readback.patch'
        if route.exists():
            apply(route)
        for name, local in files.items():
            assert (stage / name).read_bytes() == (source / name).read_bytes(), name
            assert (stage / name).read_bytes() == (root / local).read_bytes(), name
        print('PASS: endpoint commit and switch follow-ups reproduce the current source')
        raise SystemExit(0)
    hashes = {}
    diff = []
    for name, local in files.items():
        before = (stage / name).read_bytes()
        after = (root / local).read_bytes()
        assert after == (source / name).read_bytes(), name
        assert digest(before) == previous[name]['after_sha256'], name
        hashes[name] = {'before_sha256': digest(before), 'after_sha256': digest(after)}
        diff.append(f'diff --git a/{name} b/{name}\n')
        diff.extend(difflib.unified_diff(before.decode().splitlines(True),
                                        after.decode().splitlines(True), 'a/'+name, 'b/'+name))
    if args.package:
        if patch.exists() or manifest.exists():
            raise SystemExit('Follow-up already exists')
        patch.write_text(''.join(diff))
        manifest.write_text(json.dumps(hashes, indent=2)+'\n')
    assert hashes == json.loads(manifest.read_text())
    apply(patch)
    for name in files:
        assert (stage / name).read_bytes() == (source / name).read_bytes(), name
print('PASS: endpoint follow-up reproduces all three files over the pinned predecessors')
