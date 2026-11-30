import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import sys
from installer import sha,verify_release,atom_json


def grub_path(linux_path,mount):
    relative=Path(linux_path).relative_to(mount['target'])
    return '/'+str(Path(mount['fsroot'].lstrip('/'))/relative)


def grub_entry(kernel,cmdline,mount,microcode=False):
    args=[s for s in shlex.split(cmdline) if not s.startswith(('BOOT_IMAGE=','initrd=','nvidia_drm.modeset=','nvidia_drm.vblank=','nvidia_drm.fbdev='))]
    if not any(s.startswith('root=') for s in args):raise ValueError('Root filesystem kernel argument is unavailable')
    args+=['nvidia_drm.modeset=1','nvidia_drm.vblank=1','nvidia_drm.fbdev=0']
    base=Path('/boot/optimus-control')/kernel
    initrds=([grub_path('/boot/intel-ucode.img',mount)] if microcode else [])+[grub_path(base/'initramfs.img',mount)]
    quote=shlex.quote
    return "#!/bin/sh\nexec tail -n +3 \"$0\"\n"+"menuentry 'Optimus Control (experimental)' --id optimus-control {\n"+\
        '    search --no-floppy --fs-uuid --set=root '+quote(mount['uuid'])+'\n'+\
        '    linux '+quote(grub_path(base/'vmlinuz',mount))+' '+' '.join(quote(s) for s in args)+'\n'+\
        '    initrd '+' '.join(quote(s) for s in initrds)+'\n}\n'


def prepare(prefix,sysroot=Path('/'),apply=False,mount=None,cmdline=None):
    release=(prefix/'current').resolve();receipt=json.loads((release/'receipt.json').read_text());verify_release(release,receipt)
    if not any(name.startswith('platform-') for name in receipt['components']):raise ValueError('Install the platform component first')
    profiles=list((release/'manifests/profiles').glob('*.json'))
    if len(profiles)!=1:raise ValueError('Exactly one installed platform profile is required')
    profile=json.loads(profiles[0].read_text());kernel=profile['kernel']
    installed=json.loads((release/'installation.json').read_text())
    identity=installed.get('platform_profile')
    if identity:
        if identity!=profile.get('id'):raise ValueError('Installed platform metadata is inconsistent')
        sys.path.insert(0,str(release/'policy'))
        from platform_profiles import load_profile, matches_dmi, firmware_matches
        hardware=load_profile(release/'share/platforms'/(identity+'.json'))
        if hardware['id']!=identity or not matches_dmi(hardware,sysroot) or not firmware_matches(hardware,sysroot):
            raise ValueError('Hardware/firmware profile mismatch')
    if sysroot==Path('/'):
        for field,file in (('product','product_name'),('bios','bios_version')):
            if (sysroot/'sys/class/dmi/id'/file).read_text().strip()!=profile[field]:raise ValueError('Platform profile does not match this machine')
    if not (release/'kernel/vmlinuz').is_file() or not (release/'kernel/initramfs.img').is_file():raise ValueError('Kernel boot artifacts are absent')
    secure=list((sysroot/'sys/firmware/efi/efivars').glob('SecureBoot-*'))
    if any(p.read_bytes()[4:5]==b'\x01' for p in secure):raise ValueError('This unsigned experimental kernel is not prepared for Secure Boot')
    if mount is None:
        if sysroot!=Path('/'):raise ValueError('Provide mount information for a staged filesystem')
        value=json.loads(subprocess.check_output(['findmnt','--json','-T','/boot','-o','UUID,TARGET,FSROOT'],text=True))
        mount=value['filesystems'][0]
    if not mount.get('uuid'):raise ValueError('Boot filesystem UUID is unavailable')
    if cmdline is None:cmdline=(sysroot/'proc/cmdline').read_text()
    data=grub_entry(kernel,cmdline,mount,(sysroot/'boot/intel-ucode.img').is_file())
    mapping={f'boot/optimus-control/{kernel}/vmlinuz':release/'kernel/vmlinuz',
             f'boot/optimus-control/{kernel}/initramfs.img':release/'kernel/initramfs.img'}
    modules=release/'kernel/modules'
    for path in modules.rglob('*'):
        if path.is_file():mapping['usr/lib/modules/'+str(path.relative_to(modules))]=path
    text={
        'etc/grub.d/45_optimus_control':data,
        'etc/udev/rules.d/70-optimus-control.rules':'SUBSYSTEM=="misc", KERNEL=="dmux-manual", TAG+="uaccess"\n',
        'usr/share/wayland-sessions/optimus-control.desktop':f'[Desktop Entry]\nName=Optimus Control (niri)\nComment=Experimental GPU switching session\nExec={json.dumps(str(prefix/"current/bin/optimus-session"))}\nType=Application\nDesktopNames=niri\n'
    }
    for target,source in mapping.items():
        path=sysroot/target
        if path.exists() and (path.is_symlink() or sha(path)!=sha(source)):
            raise ValueError('Existing platform file differs: '+str(path))
    plan=dict(kernel=kernel,files=len(mapping)+len(text),bootloader='grub',requires_reboot=True,
              running_driver_replaced=False,default_boot_entry_changed=False,applied=False)
    if not apply:return plan
    if sysroot==Path('/') and os.geteuid()!=0:raise ValueError('Root is required to prepare boot files')
    if sysroot==Path('/') and (not shutil.which('grub-mkconfig') or not (sysroot/'boot/grub/grub.cfg').exists()):raise ValueError('An existing GRUB installation is required')
    backup=prefix/'boot-backup'
    if backup.exists():raise ValueError('A boot preparation backup already exists; keep it for recovery')
    backup.mkdir();created=[];saved={}
    def store(target,source=None,value=None,executable=False):
        path=sysroot/target
        if path.exists():
            if source and sha(path)==sha(source):return
            dest=backup/str(len(saved));shutil.copy2(path,dest);saved[str(path)]=str(dest)
        else:created.append(str(path))
        path.parent.mkdir(parents=True,exist_ok=True)
        temporary=path.with_name('.'+path.name+'.optimus-new')
        try:
            if source:shutil.copy2(source,temporary)
            else:temporary.write_text(value);temporary.chmod(0o755 if executable else 0o644)
            temporary.replace(path)
        finally:temporary.unlink(missing_ok=True)
    try:
        for target,source in mapping.items():store(target,source=source)
        for target,value in text.items():store(target,value=value,executable=target.startswith('etc/grub.d/'))
        if sysroot==Path('/'):
            cfg=sysroot/'boot/grub/grub.cfg';saved[str(cfg)]=str(backup/'grub.cfg');shutil.copy2(cfg,backup/'grub.cfg')
            subprocess.run(['grub-mkconfig','-o',str(cfg)],check=True,timeout=60)
    except BaseException:
        for target,source in saved.items():shutil.copy2(source,target)
        for target in reversed(created):Path(target).unlink(missing_ok=True)
        atom_json(backup/'rollback.json',dict(created=created,saved=saved,rolled_back=True))
        raise
    atom_json(backup/'rollback.json',dict(created=created,saved=saved,rolled_back=False))
    return dict(plan,applied=True)
