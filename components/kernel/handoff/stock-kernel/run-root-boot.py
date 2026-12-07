#!/usr/bin/env python3
"""Boot the real initramfs with disposable NVMe/ext4 storage, without GPU passthrough."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[1]
CACHE=Path('/home/nirusaki/.cache/optimus-research/stock-compat/root-boot')

def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--image',type=Path,required=True)
    p.add_argument('--label',required=True,choices=['before','after'])
    p.add_argument('--kernel',type=Path,default=Path('/boot/vmlinuz-linux'))
    p.add_argument('--cache',type=Path,default=CACHE)
    p.add_argument('--output',type=Path)
    args=p.parse_args();args.cache.mkdir(parents=True,exist_ok=True)
    root=args.cache/'rootfs';(root/'sbin').mkdir(parents=True,exist_ok=True)
    (root/'etc').mkdir(exist_ok=True);(root/'dev').mkdir(exist_ok=True)
    (root/'usr/lib').mkdir(parents=True,exist_ok=True)
    (root/'etc/os-release').write_text('ID=optimux-boot-probe\nNAME="Optimux disposable boot probe"\n')
    subprocess.run(['cc','-Wall','-Wextra','-Werror','-O2','-static',str(HERE/'guest_root_init.c'),'-o',str(root/'sbin/init')],check=True)
    disk=args.cache/'root-ext4.img'
    if not disk.exists():
        with disk.open('wb') as f:f.truncate(256*1024*1024)
        subprocess.run(['mkfs.ext4','-F','-q','-d',str(root),str(disk)],check=True)
    kernel=args.kernel.resolve(strict=True)
    command=['qemu-system-x86_64','-enable-kvm','-m','1536M','-smp','2',
       '-kernel',str(kernel),'-initrd',str(args.image.resolve()),
       '-append','console=ttyS0 root=/dev/nvme0n1 rootfstype=ext4 rw init=/sbin/init loglevel=6 systemd.show_status=1 rd.systemd.show_status=1',
       '-drive',f'file={disk},format=raw,if=none,id=testroot',
       '-device','nvme,drive=testroot,serial=optimux-root',
       '-snapshot','-display','none','-serial','stdio','-monitor','none','-no-reboot','-vga','none','-nic','none']
    stem=args.output or PROJECT/'validation'/('stock-root-boot-'+args.label)
    stem.parent.mkdir(parents=True,exist_ok=True)
    timeout=False
    with Path(str(stem)+'.log').open('w') as log:
        try:result=subprocess.run(command,stdout=log,stderr=subprocess.STDOUT,timeout=115)
        except subprocess.TimeoutExpired:timeout=True;result=None
    log=Path(str(stem)+'.log').read_text(errors='replace')
    record=dict(label=args.label,image=str(args.image),image_sha256=sha(args.image),
        kernel_sha256=sha(kernel),root_mounted_and_init_executed='OPTIMUX_ROOT_BOOT=pass' in log,
        kernel_booted='Linux version' in log or 'systemd[' in log,
        timeout=timeout,exit_code=None if result is None else result.returncode,
        emergency_seen='emergency' in log.lower(),gpu_passthrough=False,
        host_disk_attached=False,kernel_recompiled=False,command=command)
    Path(str(stem)+'.json').write_text(json.dumps(record,indent=2)+'\n')
    print(json.dumps(record))
    if not record['kernel_booted'] or record['exit_code'] not in (None,0):raise SystemExit(1)
    if args.label=='after' and not record['root_mounted_and_init_executed']:raise SystemExit(1)

if __name__=='__main__':main()
