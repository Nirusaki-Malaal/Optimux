#!/usr/bin/env python3
"""Build the pinned compositor component, never a kernel or a live session."""
import argparse
import hashlib
import json
import os
import platform
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parent


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def command(args, cwd=None, capture=False):
    return subprocess.run(args, cwd=cwd, check=True, text=True,
                          stdout=subprocess.PIPE if capture else None).stdout


def recipe():
    value = json.loads((ROOT / 'recipe/manifest.json').read_text())
    if value.get('schema') != 1 or not re.fullmatch(r'[a-zA-Z0-9._-]+', value['id']):
        raise ValueError('Invalid recipe')
    for item in value['sources'].values():
        if not re.fullmatch(r'[a-zA-Z0-9._-]+\.patch', item['patch']):
            raise ValueError('Invalid patch path')
        if not re.fullmatch(r'[a-f0-9]{40}', item['base_commit']):
            raise ValueError('Invalid source revision')
        if sha(ROOT / 'recipe' / item['patch']) != item['patch_sha256']:
            raise ValueError('Source patch checksum mismatch')
    return value


def verify_sources(work, value):
    trees = {}
    for name, item in value['sources'].items():
        source = work / ('niri' if name == 'niri' else 'smithay-driver-work')
        head = command(['git', 'rev-parse', 'HEAD'], source, True).strip()
        tree = command(['git', 'write-tree'], source, True).strip()
        command(['git', 'diff', '--exit-code'], source)
        if head != item['base_commit'] or tree != item['patched_tree']:
            raise ValueError('Source identity mismatch: ' + name)
        trees[name] = tree
    return trees


def prepare(work, mirrors):
    value = recipe()
    work.mkdir(parents=True, exist_ok=True)
    for name, item in value['sources'].items():
        target = work / ('niri' if name == 'niri' else 'smithay-driver-work')
        if target.exists():
            raise ValueError('Source destination already exists: ' + str(target))
        if name in mirrors:
            command(['git', 'clone', '--shared', '--no-checkout', str(mirrors[name]), str(target)])
        else:
            target.mkdir()
            command(['git', 'init', '-q', str(target)])
            command(['git', 'fetch', '--depth=1', item['repository'], item['base_commit']], target)
        command(['git', 'checkout', '--detach', item['base_commit']], target)
        patch = ROOT / 'recipe' / item['patch']
        command(['git', 'apply', '--check', '--index', str(patch)], target)
        command(['git', 'apply', '--index', str(patch)], target)
    trees = verify_sources(work, value)
    (work / 'prepared.json').write_text(json.dumps(dict(recipe=value['id'], trees=trees), indent=2) + '\n')
    print(json.dumps(dict(prepared=True, trees=trees, kernel_compiled=False)))


def build(work, run_tests=True):
    value = recipe()
    trees = verify_sources(work, value)
    source = work / 'niri'
    command(['cargo', 'fetch', '--locked'], source)
    if run_tests:
        command(['cargo', 'test', '--locked', '--offline', '--release', '--all',
                 '--exclude', 'niri-visual-tests'], source)
        # Explicit software EGL coverage. These tests do not prove physical MUX switching.
        env = dict(os.environ, LIBGL_ALWAYS_SOFTWARE='1')
        subprocess.run(['cargo', 'test', '--locked', '--offline', '--release', '-p',
                        'niri', 'renderer_context_tests', '--', '--ignored', '--test-threads=1'],
                       cwd=source, env=env, check=True)
        command(['cargo', 'test', '--locked', '--release'], source / 'experiments/display-handoff')
    command(['cargo', 'build', '--locked', '--offline', '--release', '-p', 'niri'], source)
    verify_sources(work, value)
    target = Path(os.environ.get('CARGO_TARGET_DIR', source / 'target')).resolve() / 'release/niri'
    record = dict(schema=1, recipe=value['id'], trees=trees, binary_sha256=sha(target),
                  build_distribution=platform.freedesktop_os_release().get('ID','unknown'),
                  rustc=command(['rustc', '--version'], capture=True).strip(),
                  kernel_compiled=False, physical_switch_tested=False,
                  tests=['workspace-release', 'software-EGL-contexts', 'handoff-coordinator'] if run_tests else [])
    (work / 'build.json').write_text(json.dumps(record, indent=2) + '\n')
    return target


def package(work, output, binary):
    value = recipe()
    trees = verify_sources(work, value)
    record = json.loads((work / 'build.json').read_text())
    if record['recipe'] != value['id'] or record['trees'] != trees or record['binary_sha256'] != sha(binary):
        raise ValueError('Build receipt does not match binary and source')
    with binary.open('rb') as stream:
        if stream.read(6) != b'\x7fELF\x02\x01':
            raise ValueError('Build output is not a 64-bit ELF')
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as temporary:
        payload = Path(temporary) / value['id']
        (payload / 'bin').mkdir(parents=True)
        shutil.copy2(binary, payload / 'bin/niri')
        (payload / 'bin/niri').chmod(0o755)
        (payload / 'share/licenses/niri').mkdir(parents=True)
        shutil.copy2(work / 'niri/LICENSE', payload / 'share/licenses/niri/LICENSE')
        (payload / 'share/licenses/smithay').mkdir(parents=True)
        shutil.copy2(work / 'smithay-driver-work/LICENSE.txt', payload / 'share/licenses/smithay/LICENSE.txt')
        shutil.copytree(ROOT / 'recipe', payload / 'source-recipe')
        (payload / 'build.json').write_text(json.dumps(record, indent=2) + '\n')
        dependencies = command(['ldd', str(binary)], capture=True)
        if 'not found' in dependencies:
            raise ValueError('Unresolved runtime dependencies')
        (payload / 'runtime-dependencies.txt').write_text(dependencies)
        files = {str(path.relative_to(payload)):dict(sha256=sha(path), size=path.stat().st_size,
                 mode=path.stat().st_mode & 0o777) for path in sorted(payload.rglob('*')) if path.is_file()}
        manifest = dict(schema=1, id=value['id'], arch=value['arch'], distribution=record.get('build_distribution',value['distribution']),
                        files=files, source_trees=trees, kernel_compiled=False,
                        requires_patched_driver_modules=True, physical_switch_tested=False)
        (payload / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
        archive = output / (value['id'] + '.tar.gz')
        with tarfile.open(archive, 'w:gz') as tar:
            tar.add(payload, arcname=value['id'])
    source_archive = output / (value['id'] + '-source.tar.gz')
    with tarfile.open(source_archive, 'w:gz') as tar:
        for directory in ('niri', 'smithay-driver-work'):
            source = work / directory
            def source_filter(info):
                if any(part in ('.git', 'target') for part in Path(info.name).parts):
                    return None
                return info
            tar.add(source, arcname=directory, filter=source_filter)
    shutil.copy2(ROOT / 'install.py', output / 'install-niri.py')
    artifacts = [archive, source_archive, output / 'install-niri.py']
    (output / 'SHA256SUMS').write_text(''.join(sha(path) + '  ' + path.name + '\n' for path in artifacts))
    return archive


def upstream_check(output):
    value = recipe()
    result = {}
    for name, item in value['sources'].items():
        head = command(['git', 'ls-remote', item['repository'], 'HEAD'], capture=True).split()[0]
        result[name] = dict(supported_base=item['base_commit'], upstream_head=head,
                            new_revision=head != item['base_commit'])
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['prepare', 'build', 'package', 'upstream-check'])
    parser.add_argument('--skip-tests', action='store_true', help='Build only the executable; full validation remains the CI default')
    parser.add_argument('--work', type=Path, default=Path('work'))
    parser.add_argument('--output', type=Path, default=Path('dist'))
    parser.add_argument('--mirror', action='append', default=[], help='Local audit only: name=repository')
    args = parser.parse_args()
    work, output = args.work.resolve(), args.output.resolve()
    if args.command == 'prepare':
        prepare(work, {key:Path(path).resolve() for key, path in (item.split('=', 1) for item in args.mirror)})
    elif args.command == 'build':
        binary = build(work, run_tests=not args.skip_tests)
        print(package(work, output, binary))
    elif args.command == 'package':
        binary = Path(os.environ.get('CARGO_TARGET_DIR', work / 'niri/target')).resolve() / 'release/niri'
        print(package(work, output, binary))
    else:
        upstream_check(output / 'upstream.json')


if __name__ == '__main__':
    main()
