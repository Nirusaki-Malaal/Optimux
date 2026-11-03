#!/usr/bin/env python3
"""Append endpoint publication to the frozen i915 reservation RFC."""
import argparse
import difflib
import hashlib
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile

root = Path(__file__).resolve().parent.parent
p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--apply', action='store_true')
a = p.parse_args()
source = Path((root / 'source-path.txt').read_text().strip())
old_manifest = json.loads((root / 'patches/i915-source-manifest.json').read_text())
with tempfile.TemporaryDirectory(prefix='i915-publication-base-') as temp:
    stage = Path(temp)
    with tarfile.open(root / 'downloads/linux-7.3.4.tar.xz') as tar:
        for name, hashes in old_manifest.items():
            if hashes['before_sha256'] is not None:
                raw = tar.extractfile('linux-7.3.4/' + name).read()
                assert hashlib.sha256(raw).hexdigest() == hashes['before_sha256'], name
                dest = stage / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(raw)
    subprocess.run(['git', 'apply', str(root / 'patches/0002-i915-endpoint-reservations.patch')], cwd=stage, check=True)
    for name, hashes in old_manifest.items():
        assert hashlib.sha256((stage / name).read_bytes()).hexdigest() == hashes['after_sha256'], name
    names = ['drivers/gpu/drm/i915/i915_driver.c',
             'drivers/gpu/drm/i915/i915_handoff.c', 'drivers/gpu/drm/i915/i915_handoff.h']
    chunks, manifest, states = [], {}, []
    for name in names:
        before = (stage / name).read_text()
        if name.endswith('i915_driver.c'):
            anchor = '\tintel_runtime_pm_enable(&dev_priv->runtime_pm);'
            assert before.count(anchor) == 1
            after = before.replace(anchor, anchor + '\n\n'
                '\tret = i915_handoff_publish(dev_priv);\n'
                '\tif (ret && ret != -EOPNOTSUPP)\n'
                '\t\tdrm_warn(&dev_priv->drm, "Handoff endpoint publication failed: %d\\n", ret);')
        else:
            after = (root / 'i915' / Path(name).name).read_text()
        chunks.append(f'diff --git a/{name} b/{name}\n')
        chunks.extend(difflib.unified_diff(before.splitlines(True), after.splitlines(True), fromfile='a/' + name, tofile='b/' + name))
        hashes = {'before_sha256': hashlib.sha256(before.encode()).hexdigest(),
                  'after_sha256': hashlib.sha256(after.encode()).hexdigest()}
        manifest[name] = hashes
        digest = hashlib.sha256((source / name).read_bytes()).hexdigest()
        if digest == hashes['after_sha256']:
            states.append('after')
        elif digest == hashes['before_sha256']:
            states.append('before')
        else:
            raise RuntimeError('unexpected i915 publication source: ' + name)
    patch = root / 'patches/0004-i915-endpoint-publication.patch'
    patch.write_text(''.join(chunks))
    (root / 'patches/i915-publication-source-manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    if a.apply:
        if all(s == 'before' for s in states):
            subprocess.run(['git', 'apply', '--check', str(patch)], cwd=source, check=True)
            subprocess.run(['git', 'apply', str(patch)], cwd=source, check=True)
        elif not all(s == 'after' for s in states):
            raise RuntimeError('partially applied i915 publication patch')
print('Packaged i915 endpoint publication without changing patch 2')
