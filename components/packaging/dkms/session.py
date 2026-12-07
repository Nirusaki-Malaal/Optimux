#!/usr/bin/python3
"""Validate loaded DKMS modules before starting a managed compositor session."""
import hashlib
import json
import os
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parent


def build_id(path):
    data = path.read_bytes()
    cursor = 0
    while cursor + 12 <= len(data):
        namesz, descsz, kind = struct.unpack_from('<III', data, cursor)
        cursor += 12
        name = data[cursor:cursor + namesz].rstrip(b'\0')
        cursor += (namesz + 3) & ~3
        value = data[cursor:cursor + descsz]
        cursor += (descsz + 3) & ~3
        if name == b'GNU' and kind == 3:
            return value.hex()
    raise RuntimeError('Missing module build ID: ' + str(path))


def verify():
    manifest = json.loads((ROOT / 'manifest.json').read_text())
    if os.uname().release != manifest['kernel']:
        raise RuntimeError('The Optimux runtime does not match the running kernel')
    if Path('/sys/module/nvidia/version').read_text().strip() != manifest['nvidia_version']:
        raise RuntimeError('Reboot to load the matching NVIDIA driver')
    library = Path('/usr/lib/libnvidia-ml.so.1')
    if not library.is_file() or library.resolve().name != 'libnvidia-ml.so.' + manifest['nvidia_version']:
        raise RuntimeError('NVIDIA userspace differs from the loaded module; reboot after the update')
    for name, record in manifest['kernel_modules'].items():
        note = Path('/sys/module') / name.replace('-', '_') / 'notes/.note.gnu.build-id'
        if build_id(note) != record['elf_build_id']:
            raise RuntimeError('Reboot to load the updated Optimux module: ' + name)
    if not Path('/dev/dmux-manual').exists():
        raise RuntimeError('The Optimux coordinator is not loaded')
    if Path('/sys/module/nvidia_drm/parameters/vblank').read_text().strip() not in ('Y', '1'):
        raise RuntimeError('The Optimux NVIDIA vblank option is not enabled')
    if manifest.get('niri_sha256') is not None:
        with (ROOT / 'bin/niri').open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != manifest['niri_sha256']:
                raise RuntimeError('Compositor binary differs from the staged runtime')
    return manifest


if __name__ == '__main__':
    try:
        verify()
        if not (ROOT/'bin/niri').is_file():raise RuntimeError('Install the niri compositor component first')
        os.execv(ROOT / 'bin/niri', ['niri', '--session'])
    except (OSError, RuntimeError, ValueError, KeyError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
