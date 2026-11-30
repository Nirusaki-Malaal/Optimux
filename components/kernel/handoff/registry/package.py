#!/usr/bin/env python3
"""Package the optional DRM endpoint registry from verified 7.3.4 sources."""
import difflib
import hashlib
import json
from pathlib import Path
import tarfile

root = Path(__file__).resolve().parent.parent
archive = root / 'downloads/linux-7.3.4.tar.xz'
assert hashlib.sha256(archive.read_bytes()).hexdigest() == json.loads((root / 'source-verification.json').read_text())['sha256']
name = 'drivers/gpu/drm/Makefile'
with tarfile.open(archive) as tar:
    before = tar.extractfile('linux-7.3.4/' + name).read().decode()
anchor = 'drm-$(CONFIG_COMPAT) += drm_ioc32.o'
assert before.count(anchor) == 1
pairs = {name: (before, before.replace(anchor, 'drm-$(CONFIG_DRM_DMUX_AUTH_EPOCH) += drm_display_handoff.o\n' + anchor))}
for dest, local in [('drivers/gpu/drm/drm_display_handoff.c', 'drm_display_handoff.c'),
                    ('include/drm/drm_display_handoff.h', 'drm_display_handoff.h')]:
    pairs[dest] = ('', (root / 'registry' / local).read_text())
chunks, manifest = [], {}
for name, (before, after) in pairs.items():
    chunks.append(f'diff --git a/{name} b/{name}\n')
    if not before:
        chunks.append('new file mode 100644\n')
    chunks.extend(difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                  fromfile='a/' + name if before else '/dev/null', tofile='b/' + name))
    manifest[name] = {'before_sha256': hashlib.sha256(before.encode()).hexdigest() if before else None,
                      'after_sha256': hashlib.sha256(after.encode()).hexdigest()}
(root / 'patches/0003-drm-endpoint-registry.patch').write_text(''.join(chunks))
(root / 'patches/endpoint-source-manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
print('Packaged optional three-file DRM registry RFC from verified archive')
