#!/usr/bin/env python3
"""Package/apply the i915 reservation RFC against verified 7.3.4 preimages."""
import argparse
import difflib
import hashlib
import json
from pathlib import Path
import subprocess
import tarfile

root = Path(__file__).resolve().parent.parent
if (root / 'patches/i915-publication-source-manifest.json').exists():
    raise SystemExit('Patch 2 is frozen; use package-publication.py for its follow-up')
p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--source', type=Path)
p.add_argument('--apply', action='store_true')
a = p.parse_args()
source = (a.source or Path((root / 'source-path.txt').read_text().strip())).resolve()
archive = root / 'downloads/linux-7.3.4.tar.xz'
expected_archive = json.loads((root / 'source-verification.json').read_text())['sha256']
assert hashlib.sha256(archive.read_bytes()).hexdigest() == expected_archive
prefix = 'drivers/gpu/drm/i915/'
originals = {}
with tarfile.open(archive) as tar:
    for name in ('Makefile', 'i915_drv.h', 'i915_driver.c'):
        originals[prefix + name] = tar.extractfile('linux-7.3.4/' + prefix + name).read().decode()
modified = dict(originals)

def replace(name, before, after):
    key = prefix + name
    assert modified[key].count(before) == 1, (name, before)
    modified[key] = modified[key].replace(before, after, 1)

replace('Makefile', '\ti915_gmch.o \\\n', '\ti915_gmch.o \\\n\ti915_handoff.o \\\n')
replace('i915_drv.h', '#include "i915_gpu_error.h"',
        '#include "i915_gpu_error.h"\n#include "i915_handoff.h"')
replace('i915_drv.h', '\tbool do_release;',
        '\tbool do_release;\n\n\tstruct i915_handoff_gate handoff;')
replace('i915_driver.c', '\tpci_set_drvdata(pdev, &i915->drm);',
        '\ti915_handoff_init(i915);\n\tpci_set_drvdata(pdev, &i915->drm);')
replace('i915_driver.c', 'static const struct drm_driver i915_drm_driver;',
        'static const struct drm_driver i915_drm_driver;\n\n'
        'bool i915_handoff_is_device(struct drm_device *dev)\n'
        '{\n\treturn dev->driver == &i915_drm_driver;\n}')
replace('i915_driver.c',
        '\twakeref = intel_runtime_pm_get(&i915->runtime_pm);\n\n\ti915_driver_unregister(i915);',
        '\t/* Close admission before unregister disables PM/display resources. */\n'
        '\ti915_handoff_retire(i915);\n'
        '\twakeref = intel_runtime_pm_get(&i915->runtime_pm);\n\n\ti915_driver_unregister(i915);')
replace('i915_driver.c',
        'void i915_driver_shutdown(struct drm_i915_private *i915)\n{\n'
        '\tstruct intel_display *display = i915->display;\n',
        'void i915_driver_shutdown(struct drm_i915_private *i915)\n{\n'
        '\tstruct intel_display *display = i915->display;\n\n'
        '\ti915_handoff_retire(i915);\n')
replace('i915_driver.c', '\tintel_pxp_resume_complete(i915->pxp);',
        '\tintel_pxp_resume_complete(i915->pxp);\n\ti915_handoff_resume_complete(i915);')
replace('i915_driver.c',
        'static int i915_drm_prepare(struct drm_device *dev)\n{\n'
        '\tstruct drm_i915_private *i915 = to_i915(dev);\n',
        'static int i915_drm_prepare(struct drm_device *dev)\n{\n'
        '\tstruct drm_i915_private *i915 = to_i915(dev);\n\tint ret;\n\n'
        '\tret = i915_handoff_suspend_prepare(i915);\n\tif (ret)\n\t\treturn ret;\n')
replace('i915_driver.c', '\treturn i915_gem_backup_suspend(i915);',
        '\tret = i915_gem_backup_suspend(i915);\n'
        '\tif (ret)\n\t\ti915_handoff_resume_complete(i915);\n\treturn ret;')
for name in ('i915_handoff.c', 'i915_handoff.h'):
    originals[prefix + name] = ''
    modified[prefix + name] = (root / 'i915' / name).read_text()

chunks, manifest, states = [], {}, []
for name, after in modified.items():
    before = originals[name]
    entry = {'before_sha256': hashlib.sha256(before.encode()).hexdigest() if before else None,
             'after_sha256': hashlib.sha256(after.encode()).hexdigest()}
    manifest[name] = entry
    chunks.append(f'diff --git a/{name} b/{name}\n')
    if not before:
        chunks.append('new file mode 100644\n')
    chunks.extend(difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                  fromfile='a/' + name if before else '/dev/null', tofile='b/' + name))
    path = source / name
    digest = hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None
    if digest == entry['after_sha256']:
        states.append('after')
    elif digest == entry['before_sha256']:
        states.append('before')
    else:
        raise RuntimeError('unexpected source contents: ' + name)
patch = root / 'patches/0002-i915-endpoint-reservations.patch'
patch.write_text(''.join(chunks))
(root / 'patches/i915-source-manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
if a.apply:
    if all(s == 'before' for s in states):
        subprocess.run(['git', 'apply', '--check', str(patch)], cwd=source, check=True)
        subprocess.run(['git', 'apply', str(patch)], cwd=source, check=True)
    elif not all(s == 'after' for s in states):
        raise RuntimeError('partially applied i915 RFC')
print('PASS: i915 RFC packaged from checksum-verified upstream archive; ' + ','.join(states))
