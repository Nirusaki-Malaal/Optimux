#!/usr/bin/env python3
"""Collect a same-boot panel pairing observation without issuing an ioctl."""
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys

root = Path(__file__).resolve().parent
research = root.parent.parent
manifest = json.loads((root / 'image-manifest.json').read_text())
boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
result = {'boot_id': boot, 'status': 'unverified', 'checks': {}}
checks = result['checks']
checks['new_boot'] = boot != manifest['pretest_boot_id']
checks['kernel_matches'] = Path('/proc/sys/kernel/osrelease').read_text().strip() == manifest['kernel']


def loaded_id(name):
    note = Path('/sys/module') / name.replace('-', '_') / 'notes/.note.gnu.build-id'
    if not note.is_file():
        return None
    raw = note.read_bytes()
    namesz, size, kind = struct.unpack_from('<III', raw)
    start = 12 + (namesz + 3) // 4 * 4
    if kind != 3 or raw[12:12 + namesz] != b'GNU\0' or start + size != len(raw):
        raise ValueError(f'Invalid ELF build ID in {note}')
    return raw[start:start + size].hex()


required = ('nvidia', 'nvidia-modeset', 'nvidia-drm', 'nvidia-uvm')
result['loaded_build_ids'] = {name: loaded_id(name) for name in required}
checks['module_ids_match'] = all(result['loaded_build_ids'][name] ==
                                 manifest['modules'][name]['elf_build_id'] for name in required)
# Read the NVIDIA panel child under its actual PCI companion. The DRM
# connector has no fwnode of its own on the integrated route.
nv_acpi = Path('/sys/bus/pci/devices/0000:01:00.0/firmware_node')
children = []
for adr in nv_acpi.glob('*/adr'):
    path = adr.with_name('path')
    if path.is_file() and path.read_text().strip() == r'\_SB_.PC00.PEG1.PEGP.LCD0':
        children.append({'path': path.read_text().strip(), 'adr': adr.read_text().strip()})
result['live_nvidia_panel_children'] = children
checks['nvidia_acpi_child_matches'] = (len(children) == 1 and
                                       children[0]['adr'].lower() == '0x8000a450')
if all(checks.values()):
    # Trust the boot filter as well as each record's recorded boot ID.
    journal = subprocess.run(['journalctl', '-k', '--boot=' + boot.replace('-', ''), '-o', 'json', '--no-pager'],
                             capture_output=True, text=True)
    checks['journal_readable'] = journal.returncode == 0
    if journal.returncode:
        result['journal_error'] = journal.stderr.strip()
    messages = [row['MESSAGE'] for line in journal.stdout.splitlines()
                if (row := json.loads(line)).get('_BOOT_ID') == boot.replace('-', '')
                and isinstance(row.get('MESSAGE'), str)]
    mapping = re.compile(r'Dynamic MUX native mapping installed: display (0x[0-9a-f]{8}) '
                         r'ACPI (0x[0-9a-f]{8}) DOD index (\d+)\.')
    attachment = re.compile(r'NVKMS dynamic MUX initialized for display (0x[0-9a-f]{8}); '
                            r'observed route (\w+); connector (eDP-\d+) object (\d+) type (\d+);')
    result['mapping_records'] = [match.groups() for msg in messages if (match := mapping.search(msg))]
    result['attachment_records'] = [match.groups() for msg in messages if (match := attachment.search(msg))]
    checks['unique_mapping'] = len(result['mapping_records']) == 1
    checks['unique_attachment'] = len(result['attachment_records']) == 1
    if checks['unique_mapping'] and checks['unique_attachment']:
        display, acpi, _ = result['mapping_records'][0]
        attached, route, connector, object_id, connector_type = result['attachment_records'][0]
        checks['panel_display_matches'] = (display == attached and acpi == '0x8000a450'
                                           and route == 'integrated' and connector_type == '14')
        drm = Path('/sys/class/drm')
        cards = [card for card in drm.glob('card*') if re.fullmatch(r'card\d+', card.name)]
        nv_cards = [card for card in cards if (card / 'device/driver').resolve().name == 'nvidia']
        nv = [card for card in nv_cards if card.joinpath('device').resolve().name == '0000:01:00.0']
        def read(path):
            return path.read_text().strip() if path.is_file() else None
        port = drm / (nv[0].name + '-' + connector) if len(nv) == 1 else None
        checks['nv_connector_matches'] = (len(nv_cards) == 1 and port is not None
                                          and read(port/'connector_id') == object_id
                                          and read(port/'status') == 'disconnected')
        intel = [p for p in drm.glob('card*-eDP-*')
                 if read(p/'firmware_node/path') == r'\_SB_.PC00.GFX0.DD1F'
                 and (p/'device/device').resolve().name == '0000:00:02.0'
                 and (p/'device/device/driver').resolve().name == 'i915'
                 and read(p/'status') == 'connected']
        checks['intel_connector_matches'] = len(intel) == 1
        result['intel_connector'] = str(intel[0]) if len(intel) == 1 else None
        result['nvidia_connector'] = str(port) if port else None
        checks['firmware_tables_match'] = False
        try:
            expected = [hashlib.sha256((research/'platform-acpi'/name).read_bytes()).digest()
                        for name in ('DSDT', 'SSDT5', 'SSDT13')]
            actual = {hashlib.sha256(p.read_bytes()).digest()
                      for p in Path('/sys/firmware/acpi/tables').iterdir()
                      if re.fullmatch(r'DSDT|SSDT\d*', p.name)}
            checks['firmware_tables_match'] = all(digest in actual for digest in expected)
        except PermissionError:
            result['firmware_tables_error'] = 'Live ACPI table files require read access'
    if all(checks.values()):
        result['status'] = 'same_boot_pairing_candidate'
checks['boot_unchanged'] = Path('/proc/sys/kernel/random/boot_id').read_text().strip() == boot
if not checks['boot_unchanged']:
    result['status'] = 'unverified'
print(json.dumps(result, indent=2))
sys.exit(0 if result['status'] == 'same_boot_pairing_candidate' else 1)
