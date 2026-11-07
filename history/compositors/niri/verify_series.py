#!/usr/bin/env python3
"""Apply the review series to a temporary index; never change the checkout/index."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

patches = Path(__file__).resolve().parent
root = patches.parent / 'niri-upstream'
base = (patches / 'base-commit.txt').read_text().strip()
series = [
    '0001-rendering-topology-diagnostics.patch',
    '0002-renderer-context-and-snapshot-safety.patch',
    '0003-experimental-coordinator-and-ci.patch',
    '0004-renderer-resources-on-all-gpus.patch',
    '0005-portable-compositor-captures.patch',
    '0006-output-local-composition.patch',
    '0007-output-local-image-copy-capture.patch',
    '0008-separate-logical-output-from-kms-route.patch',
    '0009-workload-policy-for-handoff-coordinator.patch',
    '0010-manual-panel-switch-control-and-compositor.patch',
    '0011-reject-missing-panel-frames-and-track-recovery-tickets.patch',
    '0012-probe-nvidia-connector-during-guarded-link-enable.patch',
    '0013-copy-intel-client-buffers-for-nvidia-manual-runtime.patch',
    '0014-share-local-client-textures-with-effects.patch',
    '0015-promote-verified-route-to-native-gpu-defaults.patch',
    '0016-gpu-transfer-probe-and-frame-timing.patch',
    '0017-prepare-capture-client-textures.patch',
    '0018-preserve-output-gamma-across-handoff.patch',
    '0019-reduce-effect-import-overhead-and-measure-pacing.patch',
    '0020-compose-manual-nvidia-cursor.patch',
    '0021-preserve-destination-vrr-clock.patch',
    '0022-measure-render-pipeline-stages.patch',
    '0023-adopt-active-panel-on-fresh-session.patch',
    '0024-adopt-native-defaults-after-deferred-connect.patch',
]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source-only', action='store_true',
                    help='compare all files except the separate docs/wiki changes')
args = parser.parse_args()
with tempfile.TemporaryDirectory(prefix='handoff-patch-check-') as tmp:
    env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / 'index'))
    def git(*args):
        return subprocess.check_output(['git', *args], cwd=root, env=env, text=True).strip()
    git('read-tree', base)
    for patch in series:
        git('apply', '--cached', '--check', str(patches / patch))
        git('apply', '--cached', str(patches / patch))
    series_tree = git('write-tree')
    git('read-tree', base)
    git('apply', '--cached', str(patches / 'complete-local-series.patch'))
    assert series_tree == git('write-tree'), 'series differs from the complete patch'
    git('read-tree', base)
    if args.source_only:
        git('add', '--all', '--', '.', ':(exclude)docs/wiki')
    else:
        git('add', '--all')
    assert series_tree == git('write-tree'), 'review series differs from current source tree'
    print(f'PASS: {len(series)} patches apply at {base}; tree {series_tree}')
