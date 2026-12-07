"""Host capabilities shared by the source installer and module deployment."""
import os
from pathlib import Path
import re
import shutil
import subprocess


def manager(which=shutil.which):
    return next((name for name in ('pacman','dnf','apt-get') if which(name)),None)


def boot_tool(which=shutil.which):
    if which('dracut') and (not which('mkinitcpio') or not (Path('/usr/lib/modules')/os.uname().release/'pkgbase').is_file()):return 'dracut'
    return 'mkinitcpio' if which('mkinitcpio') else None


def nvidia_version(root=Path('/'),query=subprocess.run):
    # Resolve libraries without opening /dev/nvidia* or waking the GPU.
    candidates=list((root/'usr').glob('lib*/libnvidia-ml.so.1'))
    candidates+=list((root/'usr/lib').glob('*/libnvidia-ml.so.1'))
    for path in candidates:
        if not path.is_file():continue
        match=re.fullmatch(r'libnvidia-ml\.so\.(\d+\.\d+(?:\.\d+)?)',path.resolve().name)
        if match:return match[1]
    return None


def source_root(version,root=Path('/')):
    if not version:return None
    for path in [root/'usr/src'/('nvidia-'+version)]:
        try:match=re.search(r'^NVIDIA_VERSION\s*=\s*(\S+)',(path/'version.mk').read_text(),re.M)
        except OSError:continue
        if match and match[1]==version and (path/'dkms.conf').is_file():return path
    return None


def image_path(kernel,root=Path('/'),tool=None):
    tool=tool or boot_tool()
    if tool=='mkinitcpio':
        pkgbase=(root/'usr/lib/modules'/kernel/'pkgbase').read_text().strip()
        if not re.fullmatch(r'[A-Za-z0-9_.+-]+',pkgbase):raise ValueError('Invalid kernel package base')
        return root/'boot'/('initramfs-'+pkgbase+'.img')
    if tool=='dracut':return root/'boot'/('initramfs-'+kernel+'.img')
    raise ValueError('No supported initramfs tool found (mkinitcpio or dracut)')


def rebuild(kernel,run=subprocess.run,tool=None):
    tool=tool or boot_tool()
    if tool=='mkinitcpio':return run(['mkinitcpio','-P'],check=True)
    if tool!='dracut':raise ValueError('No supported initramfs tool')
    modules='optimus_registry drm_handoff drm_handoff_control i915 nvidia nvidia_modeset nvidia_drm nvidia_uvm'
    return run(['dracut','--force','--kver',kernel,'--add-drivers',modules,
                '--include','/usr/lib/optimux/dkms/modprobe.conf','/etc/modprobe.d/zz-optimux-dkms.conf',
                str(image_path(kernel,tool='dracut'))],check=True)


def install_command(packages,selected=None):
    if not packages or any(not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9+_.:=@-]*',p) for p in packages):
        raise ValueError('Invalid package selection')
    selected=selected or manager()
    if selected=='pacman':return ['pacman','-S','--needed','--noconfirm',*packages]
    if selected=='dnf':return ['dnf','install','-y',*packages]
    if selected=='apt-get':return ['apt-get','install','-y',*packages]
    raise ValueError('No supported package manager; install the listed dependencies manually')


def build_dependency_command(component,selected=None):
    if component!='kwin':raise ValueError('Unsupported build dependency request')
    selected=selected or manager()
    if selected=='dnf':return ['dnf','builddep','-y','kwin']
    if selected=='apt-get':return ['apt-get','build-dep','-y','kwin']
    raise ValueError('Build dependency resolution requires DNF or apt source metadata')
