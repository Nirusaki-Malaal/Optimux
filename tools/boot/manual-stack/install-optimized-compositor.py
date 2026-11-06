#!/usr/bin/env python3
"""Build and atomically install the optimized compositor without restarting niri."""
import hashlib
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess

BASE = Path(__file__).resolve().parent
PROJECT = BASE.parent.parent
TARGET = Path('/home/nirusaki/.cache/optimus-research/niri-release')
REV = BASE / 'revisions/optimized-capture'


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def replace(source, target):
    temp = target.with_name(target.name + '.optimized-new')
    shutil.copy2(source, temp)
    temp.replace(target)
    assert sha(source) == sha(target)


def main():
    global REV
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--revision', choices=('optimized-capture', 'logical-gamma', 'frame-pacing', 'shadow-refresh', 'cursor-composition', 'vrr-clock', 'render-stages', 'native-startup', 'native-startup-events'), default='optimized-capture')
    args = parser.parse_args()
    REV = BASE / 'revisions' / args.revision
    if REV.exists():
        raise RuntimeError('Revision already exists; do not overwrite rollback evidence')
    link = PROJECT / 'niri-release-cache'
    if not link.exists():
        link.symlink_to(TARGET, target_is_directory=True)
    if link.resolve() != TARGET:
        raise RuntimeError('Unexpected release build directory')
    env = os.environ.copy()
    env['CARGO_TARGET_DIR'] = str(TARGET)
    if env.get('CARGO_PROFILE_RELEASE_OPT_LEVEL', '3') != '3':
        raise RuntimeError('Release optimization override detected')
    if 'opt-level' in env.get('RUSTFLAGS', ''):
        raise RuntimeError('RUSTFLAGS optimization override detected')
    with (PROJECT / 'validation' / (args.revision + '-release-build.log')).open('w') as log:
        subprocess.run(['cargo', 'build', '--locked', '--release', '--jobs', '4'],
                        cwd=PROJECT / 'niri-upstream', env=env,
                        stdout=log, stderr=subprocess.STDOUT, check=True)
    subprocess.run(['python3', PROJECT / 'patches/verify_series.py', '--source-only'], check=True)
    REV.mkdir(parents=True)
    binary = REV / 'niri'
    subprocess.run(['strip', '--strip-debug', '-o', str(binary), str(TARGET / 'release/niri')], check=True)
    binary.chmod(0o755)
    subprocess.run([binary, 'validate', '-c', '/home/nirusaki/.config/niri/config.kdl'], check=True)
    manifests = (BASE / 'runtime/manifest.json', Path('/opt/optimus-manual/manifest.json'))
    targets = (BASE / 'runtime/bin/niri', Path('/opt/optimus-manual/bin/niri'))
    updates = {}
    for index, (manifest, target) in enumerate(zip(manifests, targets)):
        old = json.loads(manifest.read_text())
        if sha(target) != old['niri_sha256']:
            raise RuntimeError('Existing compositor identity changed: ' + str(target))
        shutil.copy2(target, REV / ('old-niri-' + str(index)))
        shutil.copy2(manifest, REV / ('old-manifest-' + str(index) + '.json'))
        new = dict(old, niri_sha256=sha(binary), compositor_revision=args.revision,
                   build_profile='release', opt_level=3, capture_preimports=True)
        if args.revision in ('logical-gamma', 'frame-pacing', 'shadow-refresh', 'cursor-composition', 'vrr-clock', 'render-stages', 'native-startup', 'native-startup-events'):
            new['logical_output_gamma'] = True
        staged = REV / ('manifest-' + str(index) + '.json')
        staged.write_text(json.dumps(new, indent=2) + '\n')
        updates[target] = binary
        updates[manifest] = staged
    try:
        for target, source in updates.items():
            replace(source, target)
    except BaseException:
        for index, (manifest, target) in enumerate(zip(manifests, targets)):
            replace(REV / ('old-niri-' + str(index)), target)
            replace(REV / ('old-manifest-' + str(index) + '.json'), manifest)
        raise
    revision_patch = {
        'native-startup-events': '0024-adopt-native-defaults-after-deferred-connect.patch',
        'native-startup': '0023-adopt-active-panel-on-fresh-session.patch',
        'render-stages': '0022-measure-render-pipeline-stages.patch',
        'vrr-clock': '0021-preserve-destination-vrr-clock.patch',
        'cursor-composition': '0020-compose-manual-nvidia-cursor.patch',
        'shadow-refresh': '../patches-smithay/0005-refresh-shadow-textures-on-copy.patch',
        'optimized-capture': '0017-prepare-capture-client-textures.patch',
        'logical-gamma': '0018-preserve-output-gamma-across-handoff.patch',
        'frame-pacing': '0019-reduce-effect-import-overhead-and-measure-pacing.patch',
    }[args.revision]
    report = {'niri_sha256': sha(binary), 'build_profile': 'release', 'opt_level': 3,
              'source_patch_sha256': sha(PROJECT / 'patches' / revision_patch),
              'reload_required': True, 'running_compositor_restarted': False,
              'physical_165fps_verified': False, 'nautilus_artifacts_fixed_claimed': False,
              'rollback': str(REV)}
    (BASE / (args.revision + '-installation.json')).write_text(json.dumps(report, indent=2) + '\n')
    print('Installed release compositor. Existing desktop remains running; reload is required to measure it.')


if __name__ == '__main__':
    main()
