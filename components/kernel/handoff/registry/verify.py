#!/usr/bin/env python3
"""Apply or verify the optional endpoint registry in a disposable source tree."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parent.parent
p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--source', type=Path)
p.add_argument('--apply', action='store_true')
a = p.parse_args()
source = (a.source or Path((root / 'source-path.txt').read_text().strip())).resolve()
manifest = json.loads((root / 'patches/endpoint-source-manifest.json').read_text())
patch = root / 'patches/0003-drm-endpoint-registry.patch'
series = [
    (patch, manifest, []),
]
for label, filename in (
    ('endpoint-commit', '0006-drm-i915-endpoint-guarded-commit.patch'),
    ('endpoint-switch', '0007-drm-endpoint-switch-submission.patch'),
    ('endpoint-route', '0008-drm-endpoint-route-readback.patch'),
    ('endpoint-identity', '0012-drm-endpoint-panel-identity.patch'),
    ('endpoint-phase', '0013-drm-endpoint-mux-phases.patch'),
    ('endpoint-file', '0014-drm-resolve-handoff-master-files.patch'),
    ('endpoint-mode', '0015-drm-validate-manual-handoff-modes.patch'),
):
    path = root / f'patches/{label}-source-manifest.json'
    if path.exists():
        changes = {name: hashes for name, hashes in json.loads(path.read_text()).items()
                   if name in manifest}
        series.append((root / 'patches' / filename, changes,
                       [f'--include={name}' for name in changes]))

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None

expected = {name: hashes['before_sha256'] for name, hashes in manifest.items()}
actual = {name: digest(source / name) for name in manifest}
position = 0 if actual == expected else None
for index, (_, changes, _) in enumerate(series, 1):
    for name, hashes in changes.items():
        assert expected[name] == hashes['before_sha256'], name
        expected[name] = hashes['after_sha256']
    if actual == expected:
        position = index
if position is None or (position != len(series) and not a.apply):
    raise RuntimeError('registry RFC missing or partially applied')
for path, _, options in series[position:]:
    subprocess.run(['git', 'apply', *options, str(path)], cwd=source, check=True)
with tempfile.TemporaryDirectory(prefix='optimus-registry-verify-') as temp:
    stage = Path(temp)
    for name, hashes in manifest.items():
        raw = (source / name).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == expected[name], name
        if Path(name).name in ('drm_display_handoff.c', 'drm_display_handoff.h'):
            assert raw == (root / 'registry' / Path(name).name).read_bytes(), name
        dest = stage / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)
    for path, _, options in reversed(series):
        subprocess.run(['git', 'apply', '--reverse', *options, str(path)], cwd=stage, check=True)
    for name, hashes in manifest.items():
        assert digest(stage / name) == hashes['before_sha256'], name
    for path, _, options in series:
        subprocess.run(['git', 'apply', *options, str(path)], cwd=stage, check=True)
    for name, sha in expected.items():
        assert digest(stage / name) == sha, name
print('PASS: DRM registry round-trip, baseline and current source equivalence')
