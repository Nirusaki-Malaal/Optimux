#!/usr/bin/python3
"""Register checked external-module sources with DKMS. Never rebuild a kernel."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tarfile
import tempfile
import fcntl
import time
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
VERSION = '0.1.0'
KERNEL = '7.3.6'
LINUX_SHA256 = '8183d475a76a0faffa92d6cd500af421f589dfd0300a0f1060bb875e11d45723'


def host_api():
    local=HERE/'host_support.py'
    return runpy.run_path(str(local if local.is_file() else HERE.parent/'host_support.py'))


def package(archive, destination, repo=REPO):
    archive, destination = Path(archive), Path(destination)
    with archive.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != LINUX_SHA256:
            raise ValueError('Upstream Linux source checksum mismatch')
    sdk = repo / 'components/kernel/handoff/stock-kernel'
    destination.mkdir(parents=True, exist_ok=False)
    runpy.run_path(str(sdk / 'prepare-core.py'))['prepare'](destination / 'core')
    registry = destination / 'registry'
    registry.mkdir()
    for name in ('registry.c', 'registry.h', 'mode.c', 'authority.h', 'Makefile'):
        shutil.copy2(sdk / name, registry / name)
    make = (registry / 'Makefile').read_text()
    make = make.replace('obj-m += optimus_authority_probe.o\noptimus_authority_probe-y := authority_probe.o\n', '')
    (registry / 'Makefile').write_text(make)
    linux = destination / 'linux'
    linux.mkdir()
    prefix = 'linux-' + KERNEL + '/'
    with tarfile.open(archive) as source:
        members = []
        for member in source:
            if not member.name.startswith(prefix):
                continue
            name = member.name[len(prefix):]
            if name in ('Makefile', 'drivers/platform/x86/intel_ips.h') or name.startswith(('drivers/gpu/drm/i915/', 'include/trace/')):
                member.name = name
                members.append(member)
        source.extractall(linux, members=members, filter='data')
    runpy.run_path(str(repo / 'components/drivers/i915/prepare.py'))['prepare'](linux, destination / 'core')
    for name in ('kernel/handoff/stock-kernel', 'drivers/nvidia/patches',
                 'drivers/nvidia/runtime-power', 'drivers/nvidia/panel-recovery'):
        target = destination / 'components' / name
        shutil.copytree(repo / 'components' / name, target, ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copytree(HERE, destination / 'dkms', ignore=shutil.ignore_patterns('__pycache__'))
    shared=HERE/'host_support.py' if (HERE/'host_support.py').is_file() else HERE.parent/'host_support.py'
    shutil.copy2(shared,destination/'dkms/host_support.py')
    patches = repo / 'components/drivers/nvidia/patches'
    recipe = dict(schema=1, package_version=VERSION, kernel=KERNEL, nvidia=['620.73.04', '620.85.02'], linux_sha256=LINUX_SHA256,
                  patches={p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                           for p in sorted(patches.glob('[0-9][0-9][0-9][0-9]-*.patch'))})
    (destination / 'recipe.json').write_text(json.dumps(recipe, indent=2) + '\n')
    lines = ['PACKAGE_NAME="optimux"', 'PACKAGE_VERSION="' + VERSION + '"',
             'AUTOINSTALL="yes"', 'BUILD_EXCLUSIVE_KERNEL="^7\\.3\\.6-"',
             'MAKE[0]="\'python3\' dkms/build.py ${kernelver}"']
    for index, (name, path) in enumerate((('optimus_registry', 'registry'), ('drm_handoff', 'core'),
                                         ('drm_handoff_control', 'core'), ('i915', 'linux/drivers/gpu/drm/i915'))):
        lines.extend([f'BUILT_MODULE_NAME[{index}]="{name}"', f'BUILT_MODULE_LOCATION[{index}]="{path}"',
                      f'DEST_MODULE_LOCATION[{index}]="/updates/dkms"'])
    (destination / 'dkms.conf').write_text('\n'.join(lines) + '\n')
    files = {str(p.relative_to(destination)): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in sorted(destination.rglob('*')) if p.is_file()}
    (destination / 'source-receipt.json').write_text(json.dumps(dict(files=files), indent=2) + '\n')
    return recipe


def _register(archive, kernel, build=True):
    if os.geteuid() != 0:
        raise PermissionError('DKMS registration requires root')
    for program in ('dkms', 'make', 'git', 'readelf'):
        if not shutil.which(program):
            raise ValueError('Missing required tool: ' + program)
    boot=host_api()['boot_tool']()
    if not boot:raise ValueError('Install mkinitcpio or dracut before module deployment')
    destination = Path('/usr/src/optimux-' + VERSION)
    override = Path('/etc/dkms/nvidia.conf')
    if override.exists() and override.read_text() != (HERE / 'nvidia.conf').read_text():
        raise ValueError('Existing NVIDIA DKMS override needs to be merged: ' + str(override))
    if not destination.exists():
        with tempfile.TemporaryDirectory(prefix='.optimux-source-', dir='/usr/src') as temporary:
            stage = Path(temporary) / 'source'
            package(archive, stage)
            stage.replace(destination)
    else:
        receipt = json.loads((destination / 'source-receipt.json').read_text())
        for name, digest in receipt['files'].items():
            if hashlib.sha256((destination / name).read_bytes()).hexdigest() != digest:
                raise ValueError('Registered Optimux source changed: ' + name)
    selector=Path('/usr/src/optimux-current')
    temporary=selector.with_name('.optimux-current-new')
    temporary.unlink(missing_ok=True);temporary.symlink_to(destination);temporary.replace(selector)
    private = Path('/usr/lib/optimux/dkms')
    private.mkdir(parents=True, exist_ok=True)
    for name in ('nvidia.py', 'runtime.py', 'session.py', 'modprobe.conf'):
        shutil.copy2(HERE / name, private / name)
    shared=HERE/'host_support.py' if (HERE/'host_support.py').is_file() else HERE.parent/'host_support.py'
    shutil.copy2(shared,private/'host_support.py')
    override.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(HERE / 'nvidia.conf', override)
    scripts = Path('/etc/dkms/nvidia')
    scripts.mkdir(exist_ok=True)
    for name, command in [('optimux-prebuild', 'nvidia.py prepare'), ('optimux-post-install', 'runtime.py activate')]:
        path = scripts / name
        setup = ('case "$2" in *[!0-9.]*|\'\') exit 1 ;; esac\n'
                 'cd "/var/lib/dkms/nvidia/$2/build" || exit 1\n') if name == 'optimux-prebuild' else ''
        path.write_text('#!/bin/sh\n' + setup + 'exec /usr/bin/python3 /usr/lib/optimux/dkms/' + command + ' "$1"\n')
        path.chmod(0o755)
    service = Path('/etc/systemd/system/optimux-modules.service')
    shutil.copy2(HERE / service.name, service)
    if host_api()['manager']()=='pacman':
        hook = Path('/etc/pacman.d/hooks/95-optimux-modules.hook')
        hook.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(HERE / hook.name, hook)
    if boot=='mkinitcpio':
        configuration = Path('/etc/mkinitcpio.conf.d/optimux.conf')
        configuration.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(HERE / 'mkinitcpio.conf', configuration)
        hook = Path('/etc/initcpio/install/optimux')
        hook.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(HERE / 'initcpio-hook', hook)
        hook.chmod(0o755)
    subprocess.run(['systemctl', 'daemon-reload'], check=True)
    subprocess.run(['systemctl', 'enable', 'optimux-modules.service'], check=True)
    if not subprocess.check_output(['dkms', 'status', 'optimux/' + VERSION], text=True).strip():
        subprocess.run(['dkms', 'add', 'optimux/' + VERSION], check=True)
    if build:
        subprocess.run(['dkms', 'install', 'optimux/' + VERSION, '-k', kernel], check=True)
        source = Path('/usr/src')
        version = host_api()['nvidia_version']()
        if not (source / ('nvidia-' + version)).is_dir():
            raise ValueError('Install matching nvidia-open-dkms source first')
        subprocess.run(['dkms', 'build', 'nvidia/' + version, '-k', kernel, '--force'], check=True)
        subprocess.run(['dkms', 'install', 'nvidia/' + version, '-k', kernel, '--force'], check=True)
        subprocess.run([sys.executable,'-c',
            "import runpy,sys;r=runpy.run_path(sys.argv[1]);sys.exit(0 if r['activate'](sys.argv[2]) else 1)",
            str(private/'runtime.py'),kernel],check=True)
        subprocess.run(['python3', str(private / 'runtime.py'), 'synchronize'], check=True)
        image=host_api()['image_path'](kernel,tool=boot)
        subprocess.run([sys.executable,str(REPO/'components/kernel/handoff/stock-kernel/audit_initramfs.py'),
            '--image',str(image),'--kernel',kernel,'--extractor',boot,'--manifest','/opt/optimux/system/manifest.json',
            '--report','/var/lib/optimux/dkms/initramfs-audit.json'],check=True)


def source_identity(repo=REPO):
    digest=hashlib.sha256()
    for name in ('kernel/handoff/core','kernel/handoff/stock-kernel','drivers/i915',
                 'drivers/nvidia/patches','drivers/nvidia/runtime-power','drivers/nvidia/panel-recovery','packaging/dkms'):
        for path in sorted((repo/'components'/name).rglob('*')):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix!='.pyc':
                digest.update(str(path.relative_to(repo)).encode());digest.update(path.read_bytes())
    shared=repo/'components/packaging/host_support.py'
    if shared.is_file():digest.update(shared.read_bytes())
    return digest.hexdigest()[:12]


def preflight(archive,kernel,profile,repo=REPO,check_driver=True):
    if os.geteuid()!=0:raise PermissionError('DKMS installation needs root')
    if kernel.split('-')[0]!=KERNEL:raise ValueError('No reviewed kernel source recipe for '+kernel)
    headers=Path('/usr/lib/modules')/kernel/'build'
    if not (headers/'Makefile').is_file():raise ValueError('Install headers matching '+kernel+' before proceeding')
    version=host_api()['nvidia_version']()
    if check_driver and version not in ('620.73.04','620.85.02'):raise ValueError('No reviewed NVIDIA source recipe for '+str(version))
    if check_driver and not (Path('/usr/src')/('nvidia-'+version)/'version.mk').is_file():
        raise ValueError('Matching nvidia-open-dkms source package is required for '+version)
    with Path(archive).open('rb') as stream:
        if hashlib.file_digest(stream,'sha256').hexdigest()!=LINUX_SHA256:raise ValueError('Linux archive checksum differs')
    validate_profile(profile,repo)
    return version


def validate_profile(profile,repo=REPO):
    if os.geteuid()!=0:raise PermissionError('Firmware verification needs root')
    sys.path.insert(0,str(repo/'components/policy'))
    from platform_profiles import load_profile,matches_dmi,firmware_matches
    record=load_profile(profile)
    if not matches_dmi(record) or not firmware_matches(record):raise ValueError('Hardware/firmware does not match the reviewed platform profile')
    return record['id']


class Recovery:
    """Capture only the files this DKMS transaction can replace."""
    def __init__(self,kernel,backup,root=Path('/')):
        self.root,self.backup,self.kernel=root,backup,kernel
        self.rows={}
    def paths(self):
        names=['etc/dkms/nvidia.conf','etc/dkms/nvidia/optimux-prebuild','etc/dkms/nvidia/optimux-post-install',
            'etc/systemd/system/optimux-modules.service','etc/systemd/system/multi-user.target.wants/optimux-modules.service','etc/pacman.d/hooks/95-optimux-modules.hook',
            'etc/mkinitcpio.conf.d/optimux.conf','etc/initcpio/install/optimux','etc/optimux/system.json',
            'etc/optimux/platform.json','usr/src/optimux-current','opt/optimux/system']
        names += ['usr/lib/optimux/dkms/'+n for n in ('nvidia.py','runtime.py','session.py','modprobe.conf','host_support.py')]
        names += [str(p.relative_to(self.root)) for p in (self.root/'boot').glob('initramfs*.img')]
        module_root=self.root/'usr/lib/modules'/self.kernel
        names += [str(p.relative_to(self.root)) for p in module_root.rglob('*.ko*')
                  if p.name.split('.ko')[0] in ('i915','optimus_registry','drm_handoff','drm_handoff_control','nvidia','nvidia-drm','nvidia-modeset','nvidia-uvm','nvidia-peermem')]
        return set(names)
    def save(self):
        self.backup.mkdir(parents=True,exist_ok=False)
        for name in self.paths():
            path=self.root/name
            if path.is_symlink():self.rows[name]={'link':str(path.readlink())}
            elif path.is_file():
                target=self.backup/'files'/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(path,target)
                self.rows[name]={'file':True}
            else:self.rows[name]={'absent':True}
        (self.backup/'files.json').write_text(json.dumps(self.rows,indent=2)+'\n')
    def restore(self):
        for name in self.paths()|set(self.rows):
            path=self.root/name;record=self.rows.get(name,{'absent':True})
            if path.is_file() or path.is_symlink():path.unlink()
            if record.get('absent'):continue
            path.parent.mkdir(parents=True,exist_ok=True)
            if 'link' in record:path.symlink_to(record['link'])
            else:shutil.copy2(self.backup/'files'/name,path)


def ensure_nvidia():
    sys.path.insert(0,str(REPO/'installer'))
    import modules
    target=host_api()['nvidia_version']() or modules.driver_version(modules.package_version('nvidia-utils'))
    if target and (Path('/usr/src')/('nvidia-'+target)/'version.mk').is_file():return
    if host_api()['manager']()!='pacman':
        raise ValueError('Install NVIDIA open DKMS sources matching '+str(target)+' using your existing driver provider. Optimux does not replace akmods or userspace driver packages.')
    available=modules.driver_version(modules.package_version('nvidia-open-dkms',repo=True))
    utils=modules.driver_version(modules.package_version('nvidia-utils',repo=True))
    if available not in ('620.73.04','620.85.02') or utils!=available or (target and target!=available):
        raise ValueError('Matching reviewed NVIDIA packages are unavailable; no driver package was changed')
    # Pacman's conflict question is bit 4; only the reviewed NVIDIA replacement phase uses it.
    subprocess.run(['pacman','-S','--needed','--noconfirm','--ask=4','nvidia-open-dkms','nvidia-utils'],check=True)


def register(archive,kernel,build=True,profile=None):
    global VERSION
    profiles=sorted((REPO/'components/platforms/profiles').glob('*.json'))
    if profile is None:
        if len(profiles)!=1:raise ValueError('Choose a platform profile explicitly')
        profile=profiles[0]
    preflight(archive,kernel,profile,check_driver=False)
    VERSION='0.1.0.'+source_identity()
    lockfile=Path('/run/lock/optimux-dkms.lock');lockfile.parent.mkdir(exist_ok=True,parents=True)
    with lockfile.open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise RuntimeError('Another Optimux DKMS transaction is running')
        backup=Path('/var/lib/optimux/recovery')/('installer-'+str(time.time_ns()))
        recovery=Recovery(kernel,backup);recovery.save()
        previously_registered=bool(subprocess.check_output(['dkms','status','optimux/'+VERSION],text=True).strip())
        try:
            settings=Path('/etc/optimux/system.json');settings.parent.mkdir(parents=True,exist_ok=True)
            data=json.loads(settings.read_text()) if settings.is_file() else {'control':'/opt/optimus-control'}
            profile_target=settings.with_name('platform.json');shutil.copy2(profile,profile_target)
            data.update(profile=str(profile_target),runtime='/opt/optimux/system/runtime')
            settings.write_text(json.dumps(data,indent=2)+'\n')
            ensure_nvidia()
            nvidia=preflight(archive,kernel,profile)
            _register(archive,kernel,build)
        except BaseException:
            if not previously_registered:
                subprocess.run(['dkms','remove','optimux/'+VERSION,'--all'],check=False)
            recovery.restore()
            subprocess.run(['depmod',kernel],check=True)
            subprocess.run(['systemctl','daemon-reload'],check=True)
            raise
        report={'kernel':kernel,'nvidia':nvidia,'dkms_package':'optimux/'+VERSION,
            'runtime':'/opt/optimux/system/runtime','reboot_required':True,'kernel_rebuilt':False,
            'backup':str(backup),'modules_installed':build}
        target=Path('/var/lib/optimux/dkms/install-result.json');target.parent.mkdir(parents=True,exist_ok=True)
        target.write_text(json.dumps(report,indent=2)+'\n')
        return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--linux-archive', type=Path)
    parser.add_argument('--kernel', default=os.uname().release)
    parser.add_argument('--profile',type=Path)
    parser.add_argument('--check-profile',action='store_true')
    parser.add_argument('--register-only', action='store_true')
    args = parser.parse_args()
    if args.check_profile:
        if not args.profile:parser.error('--profile is required')
        print(json.dumps({'verified_profile':validate_profile(args.profile)}))
    else:
        if not args.linux_archive:parser.error('--linux-archive is required for installation')
        print(json.dumps(register(args.linux_archive,args.kernel,not args.register_only,args.profile),indent=2))
