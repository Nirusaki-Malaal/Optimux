#!/usr/bin/env python3
"""Inspect NVIDIA runtime power through sysfs without opening GPU devices."""
import json
import struct
from pathlib import Path


def read(path):
    try:
        return path.read_text().strip()
    except OSError:
        return None


def build_id(path):
    try:
        note = path.read_bytes()
        namesz, descsz, kind = struct.unpack_from('<III', note)
        offset = 12 + ((namesz + 3) & ~3)
        if kind == 3 and note[12:12+namesz].rstrip(b'\0') == b'GNU' and len(note) >= offset+descsz:
            return note[offset:offset+descsz].hex()
    except (OSError, struct.error):
        pass
    return None


def status(root=Path('/')):
    devices = []
    for device in sorted((root/'sys/bus/pci/devices').glob('*')):
        if read(device/'vendor') != '0x10de' or not (read(device/'class') or '').startswith('0x03'):
            continue
        state = read(device/'power/runtime_status')
        devices.append(dict(
            pci=device.name, power_state=read(device/'power_state'), runtime_status=state, runtime_suspended=state == 'suspended',
            control=read(device/'power/control'),
            active_ms=read(device/'power/runtime_active_time'),
            suspended_ms=read(device/'power/runtime_suspended_time'),
            d3cold_allowed=read(device/'d3cold_allowed'),
        ))
    parameter = read(root/'sys/module/nvidia/parameters/NVreg_DynamicPowerManagement')
    expected = loaded = None
    pending = []
    compared = 0
    try:
        manifest = json.loads((root/'opt/optimux/system/manifest.json').read_text())
        for name, module in manifest.get('modules', {}).items():
            want = module.get('elf_build_id')
            actual = build_id(root/'sys/module'/name.replace('-', '_')/'notes/.note.gnu.build-id')
            if name == 'nvidia':
                expected, loaded = want, actual
            if want and actual:
                compared += 1
                if want != actual:
                    pending.append(name)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return dict(staged_nvidia_build_id=expected, loaded_nvidia_build_id=loaded,
                pending_modules=pending, reboot_required=bool(pending) if compared else None,
                boot_id=read(root/'proc/sys/kernel/random/boot_id'),
                loaded_dynamic_power_management=parameter,
                fine_grained_explicitly_selected=parameter in ('2', '0x02'),
                devices=devices, gpu_device_opened=False)


if __name__ == '__main__':
    print(json.dumps(status(), indent=2))
