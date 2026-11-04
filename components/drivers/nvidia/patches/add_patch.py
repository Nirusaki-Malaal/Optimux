#!/usr/bin/env python3
"""Append a scoped local follow-up without rewriting previous patches."""
import argparse
import difflib
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
out = Path(__file__).resolve().parent
work = out.parent / 'nvidia-driver-work'
base = Path('/usr/src/nvidia-620.70.06')
if not base.exists():
    base = out.parent / 'nvidia-source-baseline/620.70.06'
p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--name', required=True)
p.add_argument('--path', action='append', required=True)
p.add_argument('--existing-preimage', action='append', default=[],
               help='explicitly reviewed existing path=sha256 for a newly tracked baseline file')
a = p.parse_args()
reviewed = dict(value.split('=', 1) for value in a.existing_preimage)
series = sorted(out.glob('[0-9][0-9][0-9][0-9]-*.patch'))
if '/' in a.name or not a.name.endswith('.patch') or not a.name.startswith(f'{len(series)+1:04d}-'):
    p.error('name must be the next numbered patch filename')
if (out / a.name).exists():
    p.error('existing patches are immutable')
manifest = json.loads((out / 'source-manifest.json').read_text())
with tempfile.TemporaryDirectory(prefix='nv-follow-up-') as tmp:
    stage = Path(tmp)
    for name, row in manifest.items():
        if row['before_sha256'] is not None:
            raw = (base / name).read_bytes()
            assert hashlib.sha256(raw).hexdigest() == row['before_sha256'], name
            dest = stage / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(raw)
    subprocess.run(['git', 'init', '-q', '--initial-branch=verify/nv-follow-up'], cwd=stage, check=True)
    for patch in series:
        subprocess.run(['git', 'apply', str(patch)], cwd=stage, check=True)
    chunks = []
    for name in a.path:
        assert not Path(name).is_absolute() and '..' not in Path(name).parts
        old = (stage / name).read_bytes() if (stage / name).exists() else b''
        new = (work / name).read_bytes()
        assert old != new, name
        if name not in manifest:
            if (base / name).exists():
                raw = (base / name).read_bytes()
                digest = hashlib.sha256(raw).hexdigest()
                assert reviewed.get(name) == digest, 'new original preimage needs explicit review: ' + name
                # Prior patches cannot mention a previously untracked file.
                assert not (stage / name).exists(), name
                old = raw
                target = stage / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(raw)
                manifest[name] = {'before_sha256': digest}
            else:
                manifest[name] = {'before_sha256': None}
        assert old != new, name
        manifest[name]['after_sha256'] = hashlib.sha256(new).hexdigest()
        chunks.append(f'diff --git a/{name} b/{name}\n')
        if not (stage / name).exists():
            chunks.append('new file mode 100644\n')
        chunks.extend(difflib.unified_diff(old.decode().splitlines(True), new.decode().splitlines(True),
                      fromfile='a/'+name if (stage / name).exists() else '/dev/null', tofile='b/'+name))
    (out / a.name).write_text(''.join(chunks))
    (out / 'source-manifest.json').write_text(json.dumps(manifest, indent=2)+'\n')
print('Packaged ' + a.name + '; prior patches unchanged')
