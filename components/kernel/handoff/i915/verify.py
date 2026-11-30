#!/usr/bin/env python3
"""Verify the packaged i915 RFC and current local/driver copies exactly."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parent.parent
source = Path((root / 'source-path.txt').read_text().strip())
manifest = json.loads((root / 'patches/i915-source-manifest.json').read_text())
patch = root / 'patches/0002-i915-endpoint-reservations.patch'
followup_path = root / 'patches/i915-publication-source-manifest.json'
followup = json.loads(followup_path.read_text()) if followup_path.exists() else {}
commit_manifest = root / 'patches/endpoint-commit-source-manifest.json'
commit = {name: row for name, row in json.loads(commit_manifest.read_text()).items()
          if name in manifest} if commit_manifest.exists() else {}
commit_patch = root / 'patches/0006-drm-i915-endpoint-guarded-commit.patch'
selection = [f'--include={name}' for name in commit]
with tempfile.TemporaryDirectory(prefix='optimus-i915-verify-') as temp:
    stage = Path(temp)
    for name, hashes in manifest.items():
        data = (source / name).read_bytes()
        expected = commit.get(name, followup.get(name, hashes))['after_sha256']
        assert hashlib.sha256(data).hexdigest() == expected, name
        p = stage / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        if Path(name).name in ('i915_handoff.c', 'i915_handoff.h'):
            assert data == (root / 'i915' / Path(name).name).read_bytes(), name
    if commit:
        subprocess.run(['git', 'apply', '--reverse', *selection, str(commit_patch)], cwd=stage, check=True)
    if followup:
        subprocess.run(['git', 'apply', '--reverse', str(root / 'patches/0004-i915-endpoint-publication.patch')], cwd=stage, check=True)
        for name, hashes in manifest.items():
            assert hashlib.sha256((stage / name).read_bytes()).hexdigest() == hashes['after_sha256'], name
    subprocess.run(['git', 'apply', '--reverse', str(patch)], cwd=stage, check=True)
    for name, hashes in manifest.items():
        p = stage / name
        digest = hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None
        assert digest == hashes['before_sha256'], name
    subprocess.run(['git', 'apply', '--check', str(patch)], cwd=stage, check=True)
    subprocess.run(['git', 'apply', str(patch)], cwd=stage, check=True)
    if followup:
        subprocess.run(['git', 'apply', str(root / 'patches/0004-i915-endpoint-publication.patch')], cwd=stage, check=True)
    if commit:
        subprocess.run(['git', 'apply', *selection, str(commit_patch)], cwd=stage, check=True)
    for name, hashes in manifest.items():
        expected = commit.get(name, followup.get(name, hashes))['after_sha256']
        assert hashlib.sha256((stage / name).read_bytes()).hexdigest() == expected, name
print('PASS: five-file i915 RFC round-trips and matches both current source copies')
