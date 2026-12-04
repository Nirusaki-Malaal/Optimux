"""Validated platform data shared by packaging and session integration."""
import hashlib
import json
from pathlib import Path
import re

BACKENDS = {'intel-nvidia-blanking-v1'}
DMI_FILES = {'vendor': 'sys_vendor', 'product': 'product_name', 'bios': 'bios_version'}


def load_profile(path):
    profile = json.loads(Path(path).read_text())
    if not isinstance(profile,dict):
        raise ValueError('Hardware profile must be an object')
    if type(profile.get('schema')) is not int or profile['schema'] != 1 or not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,79}', profile.get('id', '')):
        raise ValueError('Invalid hardware profile identity')
    if profile.get('backend') not in BACKENDS:
        raise ValueError('Unsupported handoff backend')
    for field in DMI_FILES:
        if not isinstance(profile['dmi'].get(field), str) or not profile['dmi'][field].strip() or any(ord(c)<32 for c in profile['dmi'][field]):
            raise ValueError('Exact DMI identity is required')
    for role in ('integrated', 'discrete'):
        endpoint = profile['endpoints'][role]
        for key in ('drm_driver', 'pci_driver'):
            if not re.fullmatch(r'[A-Za-z0-9_-]+', endpoint.get(key, '')):
                raise ValueError('Invalid endpoint driver')
        if not re.fullmatch(r'\\(?:[A-Z0-9_]{1,4}\.)*[A-Z0-9_]{1,4}', endpoint.get('acpi_gpu', '')):
            raise ValueError('Invalid GPU ACPI path')
        if not re.fullmatch(r'[A-Z0-9_]{1,4}', endpoint.get('acpi_panel', '')):
            raise ValueError('Invalid panel ACPI child')
    if (profile['endpoints']['integrated']['drm_driver'], profile['endpoints']['discrete']['drm_driver']) != ('i915', 'nvidia-drm'):
        raise ValueError('This backend requires i915 and nvidia-drm')
    mask = profile.get('panel_display_mask')
    if mask is not None and (type(mask) is not int or not 0 < mask <= 0xffffffff or mask & (mask - 1)):
        raise ValueError('Invalid NVIDIA panel display mask')
    adr = profile.get('panel_adr')
    if type(adr) is not int or not 0 <= adr <= 0xffffffff:
        raise ValueError('Invalid panel ACPI identity')
    tables = profile.get('firmware_tables', [])
    if not 1 <= len(tables) <= 8 or not any(t.get('signature') == 'DSDT' for t in tables):
        raise ValueError('Firmware fingerprints are required')
    identities = set()
    for table in tables:
        if table.get('signature') not in ('DSDT', 'SSDT') or type(table.get('length')) is not int or not 36 <= table['length'] <= 16*1024*1024:
            raise ValueError('Invalid firmware table')
        if not re.fullmatch(r'[0-9a-f]{64}', table.get('sha256', '')):
            raise ValueError('Invalid firmware fingerprint')
        identity = (table['signature'], table['sha256'])
        if identity in identities:
            raise ValueError('Duplicate firmware fingerprint')
        identities.add(identity)
    readback = profile.get('route_readback')
    if readback is not None and readback != 'acer-mxds-zero':
        raise ValueError('Unknown read-only route backend')
    aliases = profile.get('output_aliases', [])
    if not aliases or len(aliases) != len(set(aliases)) or any(not re.fullmatch(r'eDP-[1-9][0-9]*', a) for a in aliases):
        raise ValueError('Invalid internal-output aliases')
    return profile


def matches_dmi(profile, sysroot=Path('/')):
    try:
        return all((sysroot / 'sys/class/dmi/id' / filename).read_text().strip() == profile['dmi'][field]
                   for field, filename in DMI_FILES.items())
    except OSError:
        return False


def firmware_matches(profile, sysroot=Path('/')):
    directory = sysroot / 'sys/firmware/acpi/tables'
    try:
        available = [(p.name, p.read_bytes()) for p in directory.iterdir() if p.is_file()]
    except OSError:
        return False
    return all(any(name.rstrip('0123456789') == item['signature'] and len(data) == item['length']
                   and hashlib.sha256(data).hexdigest() == item['sha256'] for name, data in available)
               for item in profile['firmware_tables'])


def select_profile(directory, sysroot=Path('/')):
    matches = [path for path in sorted(Path(directory).glob('*.json')) if matches_dmi(load_profile(path), sysroot)]
    if len(matches) > 1:
        raise ValueError('Ambiguous hardware profiles')
    return matches[0] if matches else None


def session_profile(root, settings):
    identity = settings.get('platform_profile')
    if not identity:
        return None
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,79}', identity):
        raise ValueError('Invalid installed profile ID')
    path = root / 'share/platforms' / (identity + '.json')
    profile = load_profile(path)
    if profile['id'] != identity or not matches_dmi(profile):
        raise ValueError('Installed hardware profile does not match this machine')
    return path
