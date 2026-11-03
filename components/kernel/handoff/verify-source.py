#!/usr/bin/env python3
"""Verify the local DRM-core RFC against recorded upstream/source hashes."""
from pathlib import Path
import hashlib
import json
import subprocess
import tempfile
root = Path(__file__).resolve().parent
source = Path((root / 'source-path.txt').read_text().strip())
manifest = json.loads((root / 'patches/source-manifest.json').read_text())
provenance = json.loads((root.parent / 'validation/drm-epoch-upstream-preimage.json').read_text())
patch = root / 'patches/0001-drm-master-epoch.patch'
with tempfile.TemporaryDirectory(prefix='dmux-drm-epoch-verify-') as tmp:
    stage = Path(tmp)
    for name, hashes in manifest.items():
        raw = (source / name).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == hashes['after_sha256'], name
        assert provenance['before_sha256'][name] == hashes['before_sha256'], name
        target = stage / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    subprocess.run(['git', 'apply', '--reverse', str(patch)], cwd=stage, check=True)
    for name, hashes in manifest.items():
        assert hashlib.sha256((stage / name).read_bytes()).hexdigest() == hashes['before_sha256'], name
    subprocess.run(['git', 'apply', '--check', str(patch)], cwd=stage, check=True)
    subprocess.run(['git', 'apply', str(patch)], cwd=stage, check=True)
    for name, hashes in manifest.items():
        assert hashlib.sha256((stage / name).read_bytes()).hexdigest() == hashes['after_sha256'], name
print('PASS: three DRM-core RFC files round-trip from verified upstream preimages to current source')
