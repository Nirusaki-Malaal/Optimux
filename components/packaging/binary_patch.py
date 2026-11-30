#!/usr/bin/env python3
"""Create or apply an exact-base niri binary delta without a local compiler."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def elf(path):
    with Path(path).open('rb') as stream:
        header = stream.read(20)
    if len(header) != 20 or header[:6] != b'\x7fELF\x02\x01' or header[18:20] != b'\x3e\x00':
        raise ValueError('Expected an x86-64 ELF executable, not a launcher script')


def create(base, patched, bundle):
    elf(base)
    elf(patched)
    bundle.mkdir(parents=True, exist_ok=False)
    try:
        delta = bundle / 'niri.delta.zst'
        subprocess.run(['zstd', '-q', '-10', '--patch-from=' + str(base),
                        str(patched), '-o', str(delta)], check=True)
        manifest = dict(schema=1, component='compositor-niri', arch='x86_64',
            encoding='zstd-reference', base_sha256=sha(base),
            target_sha256=sha(patched), target_size=patched.stat().st_size,
            delta_sha256=sha(delta), kernel_compatibility_claimed=False,
            activation='Next explicitly selected session; no running process changed')
        (bundle / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
        return manifest
    except BaseException:
        shutil.rmtree(bundle)
        raise


def apply(base, bundle, output):
    manifest = json.loads((bundle / 'manifest.json').read_text())
    if (manifest.get('schema') != 1 or manifest.get('component') != 'compositor-niri'
            or manifest.get('arch') != 'x86_64'
            or manifest.get('encoding') != 'zstd-reference'):
        raise ValueError('Unsupported binary patch format')
    size = manifest.get('target_size')
    if type(size) is not int or not 20 <= size <= 512 * 1024 * 1024:
        raise ValueError('Invalid target size')
    for field in ('base_sha256', 'target_sha256', 'delta_sha256'):
        digest = manifest.get(field, '')
        if len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
            raise ValueError('Invalid digest')
    if base.resolve() == output.resolve():
        raise ValueError('Preserve the package-owned base; choose a private output path')
    elf(base)
    if sha(base) != manifest['base_sha256']:
        raise ValueError('Unsupported niri binary: exact base hash does not match')
    delta = bundle / 'niri.delta.zst'
    if delta.is_symlink() or sha(delta) != manifest['delta_sha256']:
        raise ValueError('Binary patch checksum mismatch')
    if output.exists() or output.is_symlink():
        if output.is_symlink() or sha(output) != manifest['target_sha256']:
            raise ValueError('Output exists and is not this patched binary')
        return manifest
    output.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.niri-patch-', dir=output.parent)
    temporary = Path(temporary)
    os.close(fd)
    try:
        # A verified, trusted release manifest is required. Checksums provide
        # integrity; they do not authenticate an arbitrary downloaded bundle.
        subprocess.run(['zstd', '-q', '-d', '-f', '--memory=512MB',
                        '--patch-from=' + str(base), str(delta), '-o', str(temporary)],
                       check=True, timeout=120)
        if temporary.stat().st_size != size or sha(temporary) != manifest['target_sha256']:
            raise ValueError('Patched binary does not match the release target')
        elf(temporary)
        temporary.chmod(0o755)
        with temporary.open('rb') as stream:
            os.fsync(stream.fileno())
        # Never overwrite a file created concurrently by another installer.
        os.link(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    make = commands.add_parser('create')
    make.add_argument('--base', type=Path, required=True)
    make.add_argument('--patched', type=Path, required=True)
    make.add_argument('--bundle', type=Path, required=True)
    install = commands.add_parser('apply')
    install.add_argument('--base', type=Path, required=True)
    install.add_argument('--bundle', type=Path, required=True)
    install.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        result = (create(args.base, args.patched, args.bundle) if args.command == 'create'
                  else apply(args.base, args.bundle, args.output))
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        parser.exit(1, str(exc) + '\n')
    print(json.dumps(dict(target_sha256=result['target_sha256'],
                         local_compilation=False, running_session_changed=False)))


if __name__ == '__main__':
    main()
