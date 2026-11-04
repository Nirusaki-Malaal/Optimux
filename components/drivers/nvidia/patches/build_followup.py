#!/usr/bin/env python3
"""Keep prior boot-tested patches immutable; package an explicit follow-up."""
from pathlib import Path
import difflib
import hashlib
import json
import subprocess
import sys
import tempfile

out = Path(__file__).resolve().parent
if (out/'0007-kapi-allocation-cleanup.patch').exists():
    raise SystemExit('Patches 4 through 6 are frozen; use add_patch.py to append a follow-up.')
work = out.parent/'nvidia-driver-work'
base = Path('/usr/src/nvidia-620.70.06')
manifest = json.loads((out/'source-manifest.json').read_text())
paths = ['src/nvidia-modeset/src/nvkms-rm.c', 'tests/mux-discovery/transport.c',
         'tests/mux-discovery/eligibility.c', 'tests/mux-discovery/eligibility.py']
status_fix = '--dod-status' in sys.argv
switch_fix = '--switch-failure' in sys.argv
if status_fix and switch_fix:
    raise SystemExit('Select exactly one follow-up.')
if switch_fix:
    paths = [paths[0], 'tests/mux-discovery/switch-failure.c', 'tests/mux-discovery/switch-failure.py', 'tests/mux-discovery/README.md']
elif status_fix and (out/'0006-mux-switch-failure-link-work.patch').exists():
    raise SystemExit('Patch 5 is frozen; use --switch-failure for patch 6.')
elif status_fix:
    paths = paths[:2] + ['tests/mux-discovery/run.py']
elif (out/'0005-acpi-method-success-status.patch').exists():
    raise SystemExit('Patch 4 is frozen after v2 boot; use --dod-status for patch 5.')
with tempfile.TemporaryDirectory(prefix='mux-followup-baseline-') as tmp:
    stage = Path(tmp)
    for path, row in manifest.items():
        if row['before_sha256'] is not None:
            raw = (base/path).read_bytes()
            assert hashlib.sha256(raw).hexdigest() == row['before_sha256'], path
            destination = stage/path
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(raw)
    subprocess.run(['git', 'init', '-q', '--initial-branch=verify/mux-followup'], cwd=stage, check=True)
    series = ['0001-display-id-unsigned-shift.patch',
                 '0002-read-only-mux-discovery-and-abi-guard.patch',
                 '0003-native-mapping-and-exact-panel-edid.patch']
    if status_fix or switch_fix:
        series.append('0004-mux-eligibility-error-handling-and-diagnostics.patch')
    if switch_fix:
        series.append('0005-acpi-method-success-status.patch')
    for name in series:
        subprocess.run(['git', 'apply', str(out/name)], cwd=stage, check=True)
    chunks = []
    for path in paths:
        old = (stage/path).read_bytes() if (stage/path).exists() else None
        new = (work/path).read_bytes()
        assert old != new, path
        before = (base/path).read_bytes() if (base/path).exists() else None
        manifest[path] = {'before_sha256': hashlib.sha256(before).hexdigest() if before is not None else None,
                          'after_sha256': hashlib.sha256(new).hexdigest()}
        chunks.append(f'diff --git a/{path} b/{path}\n')
        if old is None:
            chunks.append('new file mode 100644\n')
        chunks.extend(difflib.unified_diff(old.decode().splitlines(keepends=True) if old is not None else [],
            new.decode().splitlines(keepends=True), fromfile=f'a/{path}' if old is not None else '/dev/null', tofile=f'b/{path}'))
    target = ('0006-mux-switch-failure-link-work.patch' if switch_fix else
              '0005-acpi-method-success-status.patch' if status_fix else
              '0004-mux-eligibility-error-handling-and-diagnostics.patch')
    (out/target).write_text(''.join(chunks))
    (out/'source-manifest.json').write_text(json.dumps(manifest, indent=2)+'\n')
print('Packaged follow-up; prior boot-tested patches unchanged')
