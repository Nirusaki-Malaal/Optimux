"""Read-only hardware evidence for reviewing an Optimux test candidate."""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import pwd
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
LIMIT = 2 * 1024 * 1024


def reference_file():
    installed = Path(os.environ.get('OPTIMUS_CONTROL_ROOT', HERE.parent))/'share/compatibility/acer-phn16-71.json'
    return installed if installed.is_file() else HERE.parent/'platforms/reference/acer-phn16-71.json'


def read_text(path):
    try:
        return path.read_text().strip()
    except OSError:
        return None


def method_hashes(table, name):
    """Fingerprint simple NameSeg MethodOps, not AML namespace semantics."""
    result = set()
    offset = 36
    while (offset := table.find(name.encode('ascii'), offset)) != -1:
        for size in range(1, 5):
            start = offset - size
            if start <= 36 or table[start-1] != 0x14:
                continue
            lead = table[start]
            following = lead >> 6
            if following + 1 != size:
                continue
            length = lead & (0x0F if following else 0x3F)
            for index in range(following):
                length |= table[start+1+index] << (4 + 8*index)
            end = start + length
            if offset + 5 <= end <= len(table):
                result.add(hashlib.sha256(table[offset+4:end]).hexdigest())
        offset += 4
    return result


def firmware_tables(root, method_names):
    rows, found, errors = [], {name: set() for name in method_names}, []
    directory = root/'sys/firmware/acpi/tables'
    try:
        files = sorted(p for p in directory.iterdir() if p.name == 'DSDT' or p.name.startswith('SSDT'))
    except OSError as error:
        return rows, found, [str(error)]
    for path in files:
        try:
            with path.open('rb') as stream:
                data = stream.read(LIMIT+1)
            if (len(data) < 36 or len(data) > LIMIT or data[:4] not in (b'DSDT', b'SSDT')
                    or int.from_bytes(data[4:8], 'little') != len(data) or sum(data) % 256):
                raise ValueError('Invalid ACPI length, signature or checksum')
            rows.append(dict(name=path.name, signature=data[:4].decode(), length=len(data),
                             sha256=hashlib.sha256(data).hexdigest()))
            for name in method_names:
                found[name].update(method_hashes(data, name))
        except (OSError, ValueError) as error:
            errors.append(path.name+': '+str(error))
    return rows, found, errors


def kwin_status():
    executable = shutil.which('gdbus')
    if not executable:
        return dict(state='unknown', reason='gdbus is unavailable')
    prefix = []
    environment = None
    uid = os.environ.get('SUDO_UID', '')
    if os.geteuid() == 0 and uid.isdecimal() and int(uid) > 0:
        try:
            user = pwd.getpwuid(int(uid))
            bus = Path('/run/user')/uid/'bus'
            runuser = shutil.which('runuser')
            if not runuser or bus.stat().st_uid != int(uid):
                return dict(state='unknown', reason='Desktop user session bus is unavailable')
            prefix = [runuser, '-u', user.pw_name, '--']
            environment = dict(os.environ, DBUS_SESSION_BUS_ADDRESS='unix:path='+str(bus))
        except (KeyError, OSError):
            return dict(state='unknown', reason='Desktop user session bus is unavailable')
    def call(destination, path, method):
        response = subprocess.run(prefix + [executable, 'call', '--session', '--dest', destination,
                                   '--object-path', path, '--method', method],
                                  capture_output=True, text=True, timeout=3, check=True, env=environment)
        return ast.literal_eval(response.stdout)
    try:
        names = call('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus.ListNames')[0]
        if 'org.kde.KWin' not in names:
            return dict(state='not-running', reason='No KWin service on this session bus')
        value = json.loads(call('org.kde.KWin', '/org/optimux/Handoff', 'org.optimux.Handoff1.status')[0])
        if not isinstance(value, dict):
            raise ValueError('Invalid KWin status response')
        return dict(state='experimental-adapter', advertises_native_handoff=value.get('native_handoff') is True,
                    available_targets=value.get('available_targets', []))
    except (OSError, ValueError, SyntaxError, TypeError, IndexError, subprocess.SubprocessError) as error:
        return dict(state='unavailable', reason='KWin Optimux status unavailable: '+str(error))


def collect(root=Path('/'), reference=None, profiles=None, session_reader=kwin_status):
    root = Path(root)
    reference = reference_file() if reference is None else Path(reference)
    reference = json.loads(reference.read_text())
    methods = reference['method_sha256']
    tables, observed, errors = firmware_tables(root, methods)
    identity = {name: read_text(root/'sys/class/dmi/id'/filename) for name, filename in
                [('vendor','sys_vendor'), ('product','product_name'), ('bios','bios_version'), ('board','board_name')]}
    cpu = read_text(root/'proc/cpuinfo') or ''
    cpu = next((line.split(':',1)[1].strip() for line in cpu.splitlines()
                if line.startswith('model name') and ':' in line), 'Unknown CPU')
    os_release = {}
    for line in (read_text(root/'etc/os-release') or '').splitlines():
        key, separator, value = line.partition('=')
        if separator and key in ('ID', 'VERSION_ID', 'PRETTY_NAME'):
            os_release[key] = value.strip('"')
    drivers = {key:read_text(root/path) for key,path in
               [('nvidia_version','sys/module/nvidia/version'),
                ('nvidia_modeset','sys/module/nvidia_drm/parameters/modeset'),
                ('coordinator_loaded','sys/module/drm_handoff_control/initstate')]}
    gpus = []
    directory = root/'sys/bus/pci/devices'
    if directory.is_dir():
        for device in sorted(directory.iterdir()):
            if not (read_text(device/'class') or '').startswith('0x03'):
                continue
            driver = device/'driver'
            gpus.append(dict(pci=device.name, vendor=read_text(device/'vendor'), device=read_text(device/'device'),
                             driver=driver.resolve().name if driver.is_symlink() else None,
                             acpi_path=read_text(device/'firmware_node/path'),
                             runtime_status=read_text(device/'power/runtime_status')))
    matches = {name: digest in observed[name] for name,digest in methods.items()}
    panels = []
    for connector in sorted((root/'sys/class/drm').glob('card*-eDP-*')):
        try:
            with (connector/'edid').open('rb') as stream:
                edid = stream.read(32768)
        except OSError:
            edid = b''
        panels.append(dict(connector=connector.name, status=read_text(connector/'status'),
                           modes=(read_text(connector/'modes') or '').splitlines()[:12],
                           edid_sha256=hashlib.sha256(edid).hexdigest() if edid else None))
    acpi_panels = []
    for node in sorted((root/'sys/bus/acpi/devices').glob('*')):
        path = read_text(node/'path')
        if path and path.rsplit('.',1)[-1] in ('LCD0', 'DD1F'):
            acpi_panels.append(dict(path=path, adr=read_text(node/'adr')))
    known = []
    if profiles is None:
        installed = Path(os.environ.get('OPTIMUS_CONTROL_ROOT', HERE.parent))/'share/platforms'
        profiles = installed if installed.is_dir() else HERE.parent/'platforms/profiles'
    for path in sorted(Path(profiles).glob('*.json')):
        profile = json.loads(path.read_text())
        if (all(identity.get(key) == value for key,value in profile['dmi'].items())
                and all(any(row['signature'] == item['signature'] and row['length'] == item['length']
                            and row['sha256'] == item['sha256'] for row in tables)
                        for item in profile['firmware_tables'])):
            known.append(profile['id'])
    blockers = []
    if not all(identity.get(key) == value for key,value in reference['dmi_family'].items()):
        blockers.append('Different DMI family; this reference cannot establish compatibility')
    if errors or not all(matches.values()):
        blockers.append('Firmware evidence is incomplete or reference method code differs')
    if not known:
        blockers.append('No exact reviewed firmware profile matches')
    vendors = {gpu['vendor'] for gpu in gpus}
    if not {'0x8086', '0x10de'} <= vendors:
        blockers.append('Intel and NVIDIA display devices were not both found')
    session = session_reader()
    blockers.append('KWin physical switching, recovery and sleep/wake acceptance remain unverified')
    return dict(schema=1, identity=identity, cpu=cpu, distribution=os_release, drivers=drivers,
                kernel=read_text(root/'proc/sys/kernel/osrelease'),
                gpus=gpus, panels=panels, acpi_panels=acpi_panels,
                firmware_tables=tables, method_code_matches=matches,
                exact_profiles=known, firmware_errors=errors, kwin=session, blockers=blockers,
                ready_for_switching=False, firmware_methods_executed=False, gpu_devices_opened=False,
                note='Static method fingerprints are review evidence, not namespace or physical compatibility proof.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args()
    result = collect()
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        from terminal_views import plain
        print(plain('compatibility', result))


if __name__ == '__main__':
    main()
