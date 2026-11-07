#!/usr/bin/env python3
"""Package current compositor resource work without rewriting earlier patches."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

out = Path(__file__).resolve().parent
root = out.parent / 'niri-upstream'
base = (out / 'base-commit.txt').read_text().strip()
captures = '--captures' in sys.argv
output_route = '--output-route' in sys.argv
output_capture = '--output-capture' in sys.argv
if output_capture and (out / '0008-separate-logical-output-from-kms-route.patch').exists():
    raise SystemExit('Patch 7 is frozen; use --output-route to package patch 8.')
output_local = '--output-local' in sys.argv
if output_local and (out / '0007-output-local-image-copy-capture.patch').exists():
    raise SystemExit('Patch 6 is frozen; use --output-capture to package patch 7.')
if captures and (out / '0006-output-local-composition.patch').exists():
    raise SystemExit('Patch 5 is frozen; use --output-local to package patch 6.')
if not (captures or output_local or output_capture or output_route) and (out / '0005-portable-compositor-captures.patch').exists():
    raise SystemExit('Patch 4 is frozen; use --captures to package patch 5.')
with tempfile.TemporaryDirectory(prefix='niri-resource-patch-') as tmp:
    env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / 'index'))

    def git(*args):
        return subprocess.check_output(['git', *args], cwd=root, env=env)

    git('read-tree', base)
    series = ['0001-rendering-topology-diagnostics.patch',
                  '0002-renderer-context-and-snapshot-safety.patch',
                  '0003-experimental-coordinator-and-ci.patch']
    if captures or output_local or output_capture or output_route:
        series.append('0004-renderer-resources-on-all-gpus.patch')
    if output_local or output_capture or output_route:
        series.append('0005-portable-compositor-captures.patch')
    if output_capture or output_route:
        series.append('0006-output-local-composition.patch')
    if output_route:
        series.append('0007-output-local-image-copy-capture.patch')
    for patch in series:
        git('apply', '--cached', str(out / patch))
    previous = git('write-tree').decode().strip()
    if output_route:
        git('add', '--', 'src/backend/tty.rs', 'src/niri.rs')
    elif output_capture:
        git('add', '--', 'src/backend/mod.rs', 'src/backend/tty.rs',
            'src/handlers/image_copy_capture.rs', 'src/niri.rs', 'src/render_helpers/mod.rs')
    elif output_local:
        git('add', '--', 'src/backend/tty.rs')
    else:
        git('read-tree', base)
        git('add', '--all')
    current = git('write-tree').decode().strip()
    target = '0005-portable-compositor-captures.patch' if captures else '0004-renderer-resources-on-all-gpus.patch'
    if output_local:
        target = '0006-output-local-composition.patch'
    if output_capture:
        target = '0007-output-local-image-copy-capture.patch'
    if output_route:
        target = '0008-separate-logical-output-from-kms-route.patch'
    (out / target).write_bytes(
        git('diff', '--binary', previous, current))
    (out / 'complete-local-series.patch').write_bytes(git('diff', '--binary', base, current))
    print('Packaged follow-up; earlier patches unchanged; tree ' + current)
