"""Plan the reviewed external-module stack and fetch its pinned Linux inputs."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import host

KERNEL='7.3.6'
NVIDIA=('620.73.04','620.85.02')
LINUX_SHA256='8183d475a76a0faffa92d6cd500af421f589dfd0300a0f1060bb875e11d45723'
LINUX_URL='https://cdn.kernel.org/pub/linux/kernel/v7.x/linux-'+KERNEL+'.tar.xz'


def package_version(package, repo=False, query=subprocess.run):
    command=['pacman','-Si' if repo else '-Q',package]
    try:result=query(command,capture_output=True,text=True,timeout=15,env=dict(os.environ,LC_ALL='C'))
    except (OSError,subprocess.SubprocessError):return None
    if result.returncode:return None
    if repo:
        match=re.search(r'^Version\s*:\s*(\S+)',result.stdout,re.M)
        return match[1] if match else None
    fields=result.stdout.split()
    return fields[1] if len(fields)>=2 else None


def driver_version(value):
    return value.split(':')[-1].rsplit('-',1)[0] if value else None


def inspect(root, sysroot=Path('/'), kernel=None, query=subprocess.run):
    kernel=kernel or os.uname().release
    issues=[];packages=[]
    if not (root/'components/packaging/dkms/install.py').is_file():issues.append('Module source installer requires the complete --source checkout')
    if kernel.split('-')[0]!=KERNEL:issues.append('No reviewed module recipe for '+kernel+' (supported upstream '+KERNEL+')')
    module_root=sysroot/'usr/lib/modules'/kernel
    if not (module_root/'build/Makefile').is_file():
        manager=host.manager()
        if manager=='dnf':
            headers='kernel-devel-'+kernel
            try:result=query(['dnf','repoquery','--available','--qf','%{version}-%{release}.%{arch}',headers],capture_output=True,text=True,timeout=15)
            except (OSError,subprocess.SubprocessError):result=None
            if result and result.returncode==0 and kernel in result.stdout.split():packages.append(headers)
            else:issues.append('Headers matching '+kernel+' are required: '+headers)
        elif manager=='apt-get':
            issues.append('Headers matching '+kernel+' are required: linux-headers-'+kernel)
        else:
            try:pkgbase=(module_root/'pkgbase').read_text().strip()
            except OSError:pkgbase='linux'
            headers=pkgbase+'-headers';available=package_version(headers,True,query)
            if available and available.replace('.arch','-arch')==kernel:packages.append(headers)
            else:issues.append('Headers matching '+kernel+' are unavailable; install matching headers/reboot into the supported kernel')
    current=host.nvidia_version(sysroot,query) or driver_version(package_version('nvidia-utils',query=query))
    target=current or (driver_version(package_version('nvidia-open-dkms',True,query)) if host.manager()=='pacman' else None)
    if target is None:issues.append('NVIDIA userspace library could not be identified; install matching NVIDIA userspace and open DKMS sources')
    elif target not in NVIDIA:issues.append('No reviewed NVIDIA recipe for '+str(target)+'; supported: '+', '.join(NVIDIA))
    if target and not ((sysroot/'usr/src'/('nvidia-'+target)/'version.mk').is_file() or host.source_root(target,sysroot)):
        candidate=driver_version(package_version('nvidia-open-dkms',True,query)) if host.manager()=='pacman' else None
        if candidate!=target:issues.append('Matching NVIDIA open DKMS sources are required for '+target+'; installed userspace was detected independently of the distro')
        else:packages.append('nvidia-open-dkms')
    if not current and host.manager()=='pacman':packages.append('nvidia-utils')
    profiles=sorted((root/'components/platforms/profiles').glob('*.json'))
    selected=None
    if profiles:
        import runpy
        api=runpy.run_path(str(root/'components/policy/platform_profiles.py'))
        matches=[p for p in profiles if api['matches_dmi'](api['load_profile'](p),sysroot)]
        if len(matches)==1:selected=str(matches[0])
        else:
            board=[]
            for path in profiles:
                profile=api['load_profile'](path)
                try:
                    if all((sysroot/'sys/class/dmi/id'/file).read_text().strip()==profile['dmi'][field] for field,file in [('vendor','sys_vendor'),('product','product_name')]):board.append(profile['dmi']['bios'])
                except OSError:pass
            if board:issues.append('Board is recognized; firmware compatibility needs validation. Reviewed BIOS: '+', '.join(board))
            else:issues.append('No unique reviewed hardware profile matches this machine')
    else:issues.append('No reviewed hardware profile is included')
    return dict(available=not issues,issues=issues,kernel=kernel,nvidia=target,profile=selected,
                packages=sorted(set(packages)),firmware_check='required with root before installation',reboot_required=True)


def linux_archive(cache, notify):
    cache.mkdir(parents=True,exist_ok=True)
    target=cache/('linux-'+KERNEL+'.tar.xz')
    def matches(path):
        with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()==LINUX_SHA256
    if target.is_file() and matches(target):return target
    notify('download','Downloading verified Linux module sources; the kernel will not be compiled')
    with tempfile.TemporaryDirectory(prefix='.linux-',dir=cache) as tmp:
        stage=Path(tmp)/target.name
        for attempt in range(3):
            try:
                start=last_notice=time.monotonic()
                with urllib.request.urlopen(LINUX_URL,timeout=60) as response,stage.open('wb') as output:
                    total=0
                    while chunk:=response.read(1024*1024):
                        total+=len(chunk)
                        if total>512*1024*1024:raise ValueError('Linux source download exceeds size limit')
                        if time.monotonic()-start>900:raise TimeoutError('Linux source download timed out')
                        output.write(chunk)
                        if time.monotonic()-last_notice>1:
                            notify('download','Linux sources: '+str(total//1048576)+' MiB');last_notice=time.monotonic()
                break
            except (urllib.error.URLError,TimeoutError,ConnectionError) as error:
                if isinstance(error,urllib.error.HTTPError) and error.code not in (408,429) and error.code<500:raise
                if attempt==2:raise RuntimeError('Linux source download failed: '+str(error)) from error
                notify('download','Retrying Linux source download')
        if not matches(stage):raise ValueError('Linux source archive checksum mismatch')
        stage.replace(target)
    return target
