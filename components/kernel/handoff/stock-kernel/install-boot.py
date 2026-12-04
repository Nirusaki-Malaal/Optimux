#!/usr/bin/env python3
"""Install an optional stock-kernel module-test entry without selecting it."""
import argparse
import hashlib
import json
import sys
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
from audit_initramfs import audit_image
from runtime_metadata import validate_runtime
HERE=Path(__file__).resolve().parent
REPO=HERE.parents[3]
SOURCE=REPO if (REPO/'components/policy').is_dir() else HERE.parents[1]
sys.path.insert(0,str(SOURCE/'components/policy' if (SOURCE/'components/policy').is_dir() else SOURCE/'policy'))
from platform_profiles import load_profile, matches_dmi, firmware_matches


def sha(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def capture(*args):return subprocess.check_output(args,text=True).strip()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('prefix',type=Path)
    parser.add_argument('--inspection',type=Path,help='Legacy argument; the image is always freshly audited')
    parser.add_argument('--boot-proof',type=Path,required=True)
    args=parser.parse_args();prefix=args.prefix.resolve()
    manifest=json.loads((prefix/'manifest.json').read_text())
    validate_runtime(prefix,manifest)
    hardware=load_profile(prefix/'platform-profile.json')
    if manifest.get('platform_profile')!=hardware['id'] or not matches_dmi(hardware) or not firmware_matches(hardware):
        raise ValueError('Hardware/firmware profile mismatch')
    for path in Path('/sys/firmware/efi/efivars').glob('SecureBoot-*'):
        if path.read_bytes()[4]:raise ValueError('Unsigned test modules cannot be used with Secure Boot')
    payload_audit=audit_image(prefix/'initramfs.img',manifest['kernel'],manifest)
    if not payload_audit['passed']:raise ValueError('Initramfs payload audit failed: '+str(payload_audit['errors'][:3]))
    kernel=Path(manifest['kernel_image'])
    if sha(kernel)!=manifest['kernel_sha256']:raise ValueError('Stock kernel image changed')
    for name,record in manifest['modules'].items():
        if sha(Path(record['path']))!=record['sha256']:raise ValueError('Staged module changed: '+name)
    audit=audit_image(prefix/'initramfs.img',manifest['kernel'],manifest)
    if audit['errors']:
        raise ValueError('Boot image audit failed: '+audit['errors'][0])
    proof=json.loads(args.boot_proof.read_text())
    if (not proof.get('root_mounted_and_init_executed') or
        proof.get('image_sha256')!=audit['image_sha256'] or
        proof.get('kernel_sha256')!=manifest['kernel_sha256']):
        raise ValueError('Matching real root-disk VM boot proof is required')
    (prefix/'boot-image-audit.json').write_text(json.dumps(audit,indent=2)+'\n')
    binary=prefix/'runtime/bin/niri'
    if sha(binary)!=manifest['niri_sha256']:raise ValueError('Compositor changed')
    # Preserve the original image across future distribution kernel updates.
    saved=prefix/'vmlinuz-stock'
    if saved.exists() and sha(saved)!=manifest['kernel_sha256']:raise ValueError('Saved stock image changed')
    if not saved.exists():shutil.copy2(kernel,saved)
    uuid=capture('grub-probe','--target=fs_uuid',str(saved))
    if capture('grub-probe','--target=fs_uuid',str(prefix/'initramfs.img'))!=uuid:raise ValueError('Boot files are on different filesystems')
    fstype=capture('grub-probe','--target=fs',str(saved))
    image_path=capture('grub-mkrelpath',str(saved))
    init_path=capture('grub-mkrelpath',str(prefix/'initramfs.img'))
    tokens=shlex.split(Path('/proc/cmdline').read_text())
    tokens=[token for token in tokens if not token.startswith(('BOOT_IMAGE=','nvidia_drm.vblank=','nvidia_drm.fbdev=','nvidia_drm.modeset='))]
    tokens+=['nvidia_drm.modeset=1','nvidia_drm.vblank=1','nvidia_drm.fbdev=0']
    cmdline=' '.join(shlex.quote(token) for token in tokens)
    entry=f'''menuentry 'Optimux - stock {manifest['kernel']} module test' --class arch --id optimux-stock-module-test {{
    insmod {fstype}
    search --no-floppy --fs-uuid --set=root {uuid}
    linux {shlex.quote(image_path)} {cmdline}
    initrd {shlex.quote(init_path)}
}}
'''
    script=Path('/etc/grub.d/42_optimux_stock')
    if script.exists():raise ValueError('Test boot entry already exists; inspect before replacing it')
    backup=prefix/'backup';backup.mkdir(exist_ok=True)
    cfg=Path('/boot/grub/grub.cfg');shutil.copy2(cfg,backup/'grub.cfg')
    script.write_text("#!/bin/sh\ncat <<'OPTIMUX_ENTRY'\n"+entry+'OPTIMUX_ENTRY\n');script.chmod(0o755)
    try:
        candidate=prefix/'grub.cfg.candidate'
        subprocess.run(['grub-mkconfig','-o',str(candidate)],check=True)
        subprocess.run(['grub-script-check',str(candidate)],check=True)
        if 'optimux-stock-module-test' not in candidate.read_text():raise ValueError('Generated boot entry missing')
        # Existing GRUB defaults and grubenv are not changed.
        with tempfile.NamedTemporaryFile(dir=cfg.parent,prefix='.optimux-',delete=False) as temp:
            temporary=Path(temp.name)
            temp.write(candidate.read_bytes());temp.flush()
            __import__('os').fsync(temp.fileno())
        temporary.chmod(cfg.stat().st_mode&0o777);temporary.replace(cfg)
    except BaseException:
        script.unlink(missing_ok=True)
        raise
    desktop=Path('/usr/share/wayland-sessions/optimux-stock.desktop')
    if desktop.exists():raise ValueError('Session entry already exists')
    desktop.write_text('[Desktop Entry]\nName=Optimux (stock kernel module test)\nComment=Experimental prebuilt niri with stock-kernel modules\nExec='+str(prefix/'runtime/session')+'\nType=Application\nDesktopNames=niri\n')
    rule=Path('/etc/udev/rules.d/71-optimux-stock.rules')
    rule.write_text('SUBSYSTEM=="misc", KERNEL=="dmux-manual", TAG+="uaccess"\n')
    manifest.update(boot_entry_installed=True,boot_entry_id='optimux-stock-module-test',
                    saved_kernel_image=str(saved),saved_kernel_sha256=sha(saved),
                    initramfs_sha256=sha(prefix/'initramfs.img'),
                    selected_for_next_boot=False,running_session_changed=False)
    (prefix/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print(json.dumps(dict(installed=True,kernel_recompiled=False,kernel_sha256=sha(saved),
                         stock_image_unchanged=sha(kernel)==manifest['kernel_sha256'],
                         default_boot_unchanged=True,reboot_triggered=False)))


if __name__=='__main__':main()
