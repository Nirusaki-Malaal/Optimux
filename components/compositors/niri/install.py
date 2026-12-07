#!/usr/bin/env python3
"""Install a prebuilt compositor component without compiling or restarting it."""
import argparse
import hashlib
import json
import os
import platform
from pathlib import Path, PurePosixPath
import re
import shutil
import tarfile
import tempfile


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def relative(name):
    path = PurePosixPath(name)
    if (not name or name != str(path) or path.is_absolute() or
            '..' in path.parts or '\\' in name):
        raise ValueError('Unsafe archive path')
    return path


def verify(target, manifest):
    for name, record in manifest['files'].items():
        path = target / str(relative(name))
        if path.is_symlink() or not path.is_file() or sha(path) != record['sha256']:
            raise ValueError('Installed file checksum mismatch: ' + name)
        if path.stat().st_size != record['size'] or path.stat().st_mode & 0o777 != record['mode']:
            raise ValueError('Installed file metadata mismatch: ' + name)


def install(archive, prefix, expected_sha=None, activate=False):
    if expected_sha and sha(archive) != expected_sha:
        raise ValueError('Archive checksum mismatch')
    prefix.mkdir(parents=True, exist_ok=True)
    releases = prefix / 'releases'
    releases.mkdir(exist_ok=True)
    with tarfile.open(archive, 'r:gz') as source:
        members = source.getmembers()
        manifests = [entry for entry in members if entry.name.endswith('/manifest.json')
                     and len(PurePosixPath(entry.name).parts) == 2]
        if len(manifests) != 1 or not manifests[0].isfile() or manifests[0].size > 1024*1024:
            raise ValueError('Missing or invalid component manifest')
        manifest_bytes = source.extractfile(manifests[0]).read()
        manifest = json.loads(manifest_bytes)
        component = manifest.get('id', '')
        if manifest.get('schema') != 1 or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9._-]{0,95}', component):
            raise ValueError('Invalid component identity')
        target='arch' if manifest.get('distribution')=='archlinux' else manifest.get('distribution')
        if manifest.get('arch') != os.uname().machine or target!=platform.freedesktop_os_release().get('ID'):
            raise ValueError('Unsupported component target')
        if not isinstance(manifest.get('files'), dict) or 'bin/niri' not in manifest['files']:
            raise ValueError('Missing file inventory')
        for name, record in manifest['files'].items():
            relative(name)
            if name == 'manifest.json' or not 0 <= record['size'] <= 512*1024*1024:
                raise ValueError('Invalid file inventory')
            if record['mode'] not in (0o644, 0o755):
                raise ValueError('Unsupported file mode')
        target = releases / component
        if target.is_symlink():
            raise ValueError('Release destination cannot be a symlink')
        with tempfile.TemporaryDirectory(prefix='.stage-', dir=releases) as temporary:
            stage = Path(temporary) / 'payload'
            stage.mkdir()
            seen = set()
            for member in members:
                path = relative(member.name)
                if path.parts[0] != component or member.name in seen:
                    raise ValueError('Unexpected or duplicate archive member')
                seen.add(member.name)
                if member.isdir():
                    continue
                name = str(PurePosixPath(*path.parts[1:]))
                if not member.isfile() or name not in manifest['files'] and name != 'manifest.json':
                    raise ValueError('Unlisted archive file')
                expected_size = len(manifest_bytes) if name == 'manifest.json' else manifest['files'][name]['size']
                if member.size != expected_size:
                    raise ValueError('Archive file size mismatch')
                destination = stage / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                with destination.open('xb') as output, source.extractfile(member) as incoming:
                    shutil.copyfileobj(incoming, output)
                destination.chmod(0o644 if name == 'manifest.json' else manifest['files'][name]['mode'])
            verify(stage, manifest)
            if (stage / 'manifest.json').read_bytes() != manifest_bytes:
                raise ValueError('Manifest changed during extraction')
            if target.exists():
                if (target / 'manifest.json').read_bytes() != manifest_bytes:
                    raise ValueError('Release ID already belongs to a different payload')
                verify(target, manifest)
            else:
                stage.rename(target)
    if activate:
        current = prefix / 'current'
        if current.exists() and not current.is_symlink():
            raise ValueError('Current path is not managed by this installer')
        fd, temporary = tempfile.mkstemp(prefix='.current-', dir=prefix)
        os.close(fd)
        Path(temporary).unlink()
        try:
            Path(temporary).symlink_to(Path('releases') / component)
            Path(temporary).replace(current)
        finally:
            Path(temporary).unlink(missing_ok=True)
    return dict(binary=str(target / 'bin/niri'), selected=activate,
                kernel_compiled=False, compositor_compiled=False,
                running_session_changed=False, physical_switch_verified=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--sha256')
    parser.add_argument('--prefix', type=Path, default=Path.home() / '.local/lib/optimus-niri')
    parser.add_argument('--activate', action='store_true', help='Select component; does not restart the compositor')
    args = parser.parse_args()
    try:
        print(json.dumps(install(args.archive, args.prefix, args.sha256, args.activate)))
    except (ValueError, OSError, tarfile.TarError, KeyError, TypeError) as exc:
        parser.exit(1, str(exc) + '\n')


if __name__ == '__main__':
    main()
