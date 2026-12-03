#!/usr/bin/env python3
"""Build KWin in an isolated SDK without exposing the desktop or DRM devices."""
import argparse
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
REPOSITORY = ROOT.parents[2]


def verify_source(source):
    record = json.loads((ROOT/'recipe/manifest.json').read_text())['sources']['kwin']
    git = ['git', '-C', str(source)]
    head = subprocess.check_output(git + ['rev-parse', 'HEAD'], text=True).strip()
    tree = subprocess.check_output(git + ['write-tree'], text=True).strip()
    subprocess.run(git + ['diff', '--quiet'], check=True)
    untracked = subprocess.check_output(git + ['ls-files', '--others', '--exclude-standard'], text=True).strip()
    accepted = [record, *record.get('compatible_bases', [])]
    if not any(head == base['base_commit'] and tree == base['patched_tree'] for base in accepted) or untracked:
        raise ValueError('KWin source does not match the pinned recipe; run prepare.py first')


def container(args, command):
    source = args.source.resolve(strict=True)
    verify_source(source)
    build = args.build.resolve()
    if source == build or source in build.parents:
        raise ValueError('Use a build directory outside the source tree')
    build.mkdir(parents=True, exist_ok=True)
    run = ['docker', 'run', '--rm', '--network', 'none', '--cpus', str(args.jobs), '--memory', '8g',
           '--env', 'QT_QPA_PLATFORM=offscreen', '--env', 'LIBGL_ALWAYS_SOFTWARE=1',
           '--mount', f'type=bind,src={source},dst=/src/kwin,readonly',
           '--mount', f'type=bind,src={REPOSITORY},dst=/src/optimux,readonly',
           '--mount', f'type=bind,src={build},dst=/build', args.sdk]
    subprocess.run(run + command, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['sdk', 'configure', 'build', 'test'])
    parser.add_argument('--source', type=Path)
    parser.add_argument('--build', type=Path)
    parser.add_argument('--sdk', default='optimux-kwin-sdk:6.8')
    parser.add_argument('--jobs', type=int, choices=range(1, 17), default=4)
    parser.add_argument('--targets', nargs='+', default=['kwin_wayland', 'testOutputRebind', 'testOptimuxController', 'testHandoffPrivacy'])
    parser.add_argument('--tests', default='kwin-test(OutputRebind|OptimuxController|HandoffPrivacy)')
    args = parser.parse_args()
    if args.command == 'sdk':
        subprocess.run(['docker', 'build', '--tag', args.sdk, '--file', str(ROOT/'Dockerfile'), str(ROOT)], check=True)
    elif not args.source or not args.build:
        parser.error('--source and --build are required')
    elif args.command == 'configure':
        container(args, ['cmake', '-S', '/src/kwin', '-B', '/build', '-G', 'Ninja',
                         '-DCMAKE_BUILD_TYPE=Debug', '-DCMAKE_CXX_FLAGS_DEBUG=-g1',
                         '-DKWIN_BUILD_OPTIMUX_HANDOFF=ON', '-DCMAKE_DISABLE_FIND_PACKAGE_Git=ON',
                         '-DOPTIMUX_HANDOFF_CLIENT_SOURCE_DIR=/src/optimux/components/handoff-client',
                         '-DBUILD_TESTING=ON', '-DCMAKE_EXPORT_COMPILE_COMMANDS=ON'])
    elif args.command == 'build':
        container(args, ['nice', '-n', '10', 'cmake', '--build', '/build', '--parallel', str(args.jobs), '--target', *args.targets])
    else:
        container(args, ['ctest', '--test-dir', '/build', '-R', args.tests, '--output-on-failure'])
    print(json.dumps(dict(command=args.command, kernel_compiled=False,
                          desktop_restarted=False, physical_switch_tested=False)))


if __name__ == '__main__':
    main()
