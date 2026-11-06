#!/usr/bin/env python3
"""Collect fresh same-boot identities and logs without issuing a modeset ioctl."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import runpy
import socket
import struct
import subprocess

BASE = Path(__file__).resolve().parent
RESEARCH = BASE.parent.parent
RUNTIME = Path('/opt/optimus-manual')

def read(path):
    try:
        return path.read_text().strip()
    except OSError:
        return None

def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def collect():
    boot = read(Path('/proc/sys/kernel/random/boot_id'))
    stack = json.loads((RUNTIME / 'stack-manifest.json').read_text())
    manifest = json.loads((RUNTIME / 'manifest.json').read_text())
    loaded_id = runpy.run_path(str(RUNTIME / 'session'))['build_id']
    result = {'boot_id': boot, 'kernel': read(Path('/proc/sys/kernel/osrelease')),
        'candidate_revision': stack.get('candidate_revision'),
        'observed_at': datetime.now(timezone.utc).isoformat(),
        'hardware_switch_triggered': False, 'physical_switch_proven_by_collector': False,
        'module_identities': {}, 'compositors': [], 'connectors': {}, 'backlights': {}}
    required = {**stack['modules'], **manifest.get('kernel_modules', {})}
    for name, expected in required.items():
        note = Path('/sys/module') / name.replace('-', '_') / 'notes/.note.gnu.build-id'
        try:
            actual = loaded_id(note)
            error = None
        except (OSError, RuntimeError, ValueError, struct.error) as failure:
            actual, error = None, str(failure)
        result['module_identities'][name] = {'expected': expected['elf_build_id'],
            'loaded': actual, 'matches': actual == expected['elf_build_id'], 'error': error}
    result['parameters'] = {name: read(Path('/sys/module/nvidia_drm/parameters') / name)
                            for name in ('modeset', 'vblank', 'fbdev')}
    for path in Path('/run/user/1000').glob('niri.*.sock'):
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.settimeout(3)
                client.connect(str(path))
                pid, uid, _ = struct.unpack('3i', client.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                if uid != 1000:
                    continue
                peer = {'pid': pid, 'uid': uid, 'socket': str(path),
                    'executable_sha256': sha(Path(f'/proc/{pid}/exe'))}
                peer['matches_candidate'] = peer['executable_sha256'] == manifest['niri_sha256']
                with client.makefile('rwb') as stream:
                    for request in ('PanelSwitchStatus', 'RenderingInfo'):
                        stream.write((json.dumps(request) + '\n').encode())
                        stream.flush()
                        response = stream.readline(1024 * 1024)
                        peer[request] = json.loads(response)
                result['compositors'].append(peer)
        except (OSError, ValueError) as failure:
            result.setdefault('ipc_errors', []).append({'socket': str(path), 'error': str(failure)})
    for connector in Path('/sys/class/drm').glob('card*-eDP-*'):
        result['connectors'][connector.name] = {name: read(connector / name)
            for name in ('status', 'enabled', 'dpms', 'connector_id')}
    for light in Path('/sys/class/backlight').glob('*'):
        result['backlights'][light.name] = {name: read(light / name)
            for name in ('brightness', 'actual_brightness', 'bl_power', 'max_brightness')}
    expected_tables = [sha(RESEARCH / 'platform-acpi' / name) for name in ('DSDT', 'SSDT5', 'SSDT13')]
    live_tables = {}
    try:
        live_tables = {path.name: sha(path) for path in Path('/sys/firmware/acpi/tables').iterdir()
                       if path.is_file() and re.fullmatch(r'DSDT|SSDT\d*', path.name)}
    except OSError as failure:
        result['firmware_read_error'] = str(failure)
    result['firmware_tables_match'] = all(digest in live_tables.values() for digest in expected_tables)
    result['firmware_table_hashes'] = live_tables
    journal = subprocess.run(['journalctl', '-k', '--boot=' + boot.replace('-', ''),
        '-o', 'json', '--no-pager', '--grep=dmux|MUX|NVRM|nvidia.*crtc|nvidia.*frame buffer'],
        capture_output=True, text=True, timeout=15)
    result['journal_readable'] = journal.returncode == 0
    messages = []
    for line in journal.stdout.splitlines():
        row = json.loads(line)
        if row.get('_BOOT_ID') == boot.replace('-', ''):
            messages.append({'monotonic_us': row.get('__MONOTONIC_TIMESTAMP'), 'message': row.get('MESSAGE')})
    result['kernel_messages'] = messages[-200:]
    if journal.returncode:
        result['journal_error'] = journal.stderr.strip()
    result['boot_unchanged'] = boot == read(Path('/proc/sys/kernel/random/boot_id'))
    result['candidate_loaded'] = (result['boot_unchanged'] and result['kernel'] == stack['kernel']
        and all(row['matches'] for row in result['module_identities'].values())
        and len(result['compositors']) == 1 and result['compositors'][0]['matches_candidate']
        and result['parameters']['vblank'] in ('Y', '1')
        and (not stack.get('fbdev_disabled') or result['parameters']['fbdev'] in ('N', '0'))
        and result['firmware_tables_match'])
    return result

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    result = collect()
    output = args.output or (RESEARCH / 'validation' / ('manual-live-' + result['boot_id'][:8] +
        '-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '.json'))
    with output.open('x') as destination:
        json.dump(result, destination, indent=2)
        destination.write('\n')
    print(json.dumps({'report': str(output), 'boot_id': result['boot_id'],
        'candidate_loaded': result['candidate_loaded'], 'physical_switch_proven': False}))

if __name__ == '__main__':
    main()
