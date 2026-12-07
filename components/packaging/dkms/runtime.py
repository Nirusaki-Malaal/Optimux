#!/usr/bin/python3
"""Publish matched DKMS runtime metadata while keeping distribution boot paths."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import runpy

STATE = Path('/var/lib/optimux/dkms')
ROOT = Path('/opt/optimux/dkms')
BINARY = Path('/usr/lib/optimux/niri')
SETTINGS = Path('/etc/optimux/system.json')
MODULES = ('optimus_registry', 'drm_handoff', 'drm_handoff_control', 'i915',
           'nvidia', 'nvidia-modeset', 'nvidia-drm', 'nvidia-uvm')


def atomic_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.new')
    temporary.write_text(json.dumps(data, indent=2) + '\n')
    temporary.replace(path)


def info(kernel, name, field):
    return subprocess.check_output(['modinfo', '-k', kernel, '-F', field, name], text=True).strip()


def module_record(kernel, name):
    path = Path(info(kernel, name, 'filename')).resolve(strict=True)
    if not path.is_relative_to(Path('/usr/lib/modules') / kernel):
        raise ValueError('Module is outside the target kernel tree: ' + str(path))
    if info(kernel, name, 'vermagic').split()[0] != kernel:
        raise ValueError('Module vermagic differs: ' + name)
    with tempfile.NamedTemporaryFile(suffix='.ko') as temporary:
        if path.suffix in ('.zst', '.xz', '.gz'):
            command = {'.zst': 'zstd', '.xz': 'xz', '.gz': 'gzip'}[path.suffix]
            subprocess.run([command, '-dc', str(path)], stdout=temporary, check=True)
        else:
            temporary.write(path.read_bytes())
            temporary.flush()
        notes = subprocess.check_output(['readelf', '-n', temporary.name], text=True)
    build_id = re.search(r'Build ID: ([a-f0-9]+)', notes)
    if not build_id:
        raise ValueError('Module has no build ID: ' + name)
    return dict(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest(), elf_build_id=build_id.group(1))


def activate(kernel):
    if not re.fullmatch(r'7\.3\.6-[A-Za-z0-9_.+-]+', kernel):
        return None
    subprocess.run(['depmod', kernel], check=True)
    for name in ('i915', 'nvidia-drm'):
        if 'optimus_registry' not in info(kernel, name, 'depends').split(','):
            print('Optimux: stock ' + name + ' retained for ' + kernel + '; switching remains disabled.', file=sys.stderr)
            return None
    records = {name: module_record(kernel, name) for name in MODULES}
    version = info(kernel, 'nvidia', 'version')
    binary = BINARY.resolve()
    digest = hashlib.sha256(binary.read_bytes()).hexdigest() if binary.is_file() else None
    settings=json.loads(SETTINGS.read_text())
    profile_digest=hashlib.sha256(Path(settings['profile']).read_bytes()).hexdigest()
    shared=Path(__file__).with_name('host_support.py')
    if not shared.is_file():shared=Path(__file__).resolve().parent.parent/'host_support.py'
    verifier=hashlib.sha256(Path(__file__).with_name('session.py').read_bytes()+shared.read_bytes()).hexdigest()
    identity = hashlib.sha256(json.dumps({'modules':records,'niri':digest,'profile':profile_digest,'verifier':verifier}, sort_keys=True).encode()).hexdigest()[:12]
    destination = ROOT / (kernel + '-' + version + '-' + identity)
    if not destination.exists():
        ROOT.mkdir(parents=True, exist_ok=True)
        temporary = Path(tempfile.mkdtemp(prefix='.runtime-', dir=ROOT))
        try:
            runtime = temporary / 'runtime'
            (runtime / 'bin').mkdir(parents=True)
            if digest is not None:
                shutil.copy2(binary, runtime / 'bin/niri')
            shutil.copy2(Path(__file__).with_name('session.py'), runtime / 'session')
            shared=Path(__file__).with_name('host_support.py')
            if not shared.is_file():shared=Path(__file__).resolve().parent.parent/'host_support.py'
            shutil.copy2(shared,runtime/'host_support.py')
            (runtime / 'session').chmod(0o755)
            settings = json.loads(SETTINGS.read_text())
            shutil.copy2(settings['profile'], runtime / 'platform-profile.json')
            manifest = dict(schema=1, kernel=kernel, nvidia_version=version, niri_sha256=digest,
                            kernel_modules=records, use_system_graphics_libraries=True,
                            hardware_switch_verified=False, managed_by='dkms')
            atomic_json(runtime / 'manifest.json', manifest)
            atomic_json(runtime / 'stack-manifest.json', dict(kernel=kernel, modules=records, fbdev_disabled=True))
            atomic_json(temporary / 'manifest.json', dict(manifest, modules=records, kernel_image_recompiled=False))
            temporary.chmod(0o755)
            temporary.replace(destination)
        except BaseException:
            shutil.rmtree(temporary, ignore_errors=True)
            raise
    destination.chmod(0o755)
    atomic_json(STATE / ('runtime-' + kernel + '.json'), {'prefix': str(destination), 'modules': records})
    if kernel == os.uname().release:
        select(kernel)
    return destination


def select(kernel):
    record = json.loads((STATE / ('runtime-' + kernel + '.json')).read_text())
    for name, expected in record['modules'].items():
        path = Path(info(kernel, name, 'filename')).resolve(strict=True)
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected['sha256']:
            raise ValueError('Installed Optimux modules changed: ' + name)
    target = Path(record['prefix']).resolve(strict=True)
    link = Path('/opt/optimux/system')
    if link.exists() and not link.is_symlink():
        raise ValueError('Managed runtime selector is not a symlink')
    temporary = link.with_name('.system-dkms-new')
    temporary.unlink(missing_ok=True)
    temporary.symlink_to(target)
    temporary.replace(link)


def ready():
    try:
        select(os.uname().release)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return 1
    return 0


def synchronize(tool=None):
    shared=Path(__file__).with_name('host_support.py')
    if not shared.is_file():shared=Path(__file__).resolve().parent.parent/'host_support.py'
    host=runpy.run_path(str(shared));tool=tool or host['boot_tool']()
    matched=[];stock=[]
    for directory in sorted(Path('/usr/lib/modules').iterdir()):
        if not (directory / 'build').exists():continue
        try:
            (matched if activate(directory.name) is not None else stock).append(directory.name)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
            print('Optimux: keeping normal boot fallback for '+directory.name+': '+str(error),file=sys.stderr)
            stock.append(directory.name)
    if tool=='mkinitcpio':
        if matched or any(STATE.glob('runtime-*.json')):host['rebuild'](os.uname().release,tool=tool)
    elif tool=='dracut':
        for kernel in matched:host['rebuild'](kernel,tool=tool)
        for kernel in stock:
            if (STATE/('runtime-'+kernel+'.json')).exists():
                subprocess.run(['dracut','--force','--kver',kernel,str(host['image_path'](kernel,tool=tool))],check=True)
    else:raise ValueError('No supported initramfs tool')


if __name__ == '__main__':
    action = sys.argv[1]
    if action == 'ready':
        sys.exit(ready())
    if action == 'synchronize':
        synchronize()
    elif action == 'activate':
        activate(sys.argv[2])
        synchronize()
    elif action != 'ready':
        raise SystemExit('Unknown runtime action')
