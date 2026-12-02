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
    try:
        manifest = json.loads((root/'opt/optimux/system/manifest.json').read_text())
        expected = manifest['modules']['nvidia']['elf_build_id']
        note = (root/'sys/module/nvidia/notes/.note.gnu.build-id').read_bytes()
        namesz, descsz, kind = struct.unpack_from('<III', note)
        offset = 12 + ((namesz + 3) & ~3)
        if kind == 3 and note[12:12+namesz].rstrip(b'\0') == b'GNU':
            loaded = note[offset:offset+descsz].hex()
    except (OSError, ValueError, KeyError, struct.error):
        pass
    return dict(staged_nvidia_build_id=expected, loaded_nvidia_build_id=loaded,
                reboot_required=(expected != loaded) if expected and loaded else None,
                boot_id=read(root/'proc/sys/kernel/random/boot_id'),
                loaded_dynamic_power_management=parameter,
                fine_grained_explicitly_selected=parameter in ('2', '0x02'),
                devices=devices, gpu_device_opened=False)


if __name__ == '__main__':
    print(json.dumps(status(), indent=2))
