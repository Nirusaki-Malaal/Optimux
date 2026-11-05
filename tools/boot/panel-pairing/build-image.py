#!/usr/bin/env python3
"""Stage an alternate initramfs locally. Never install modules or change /boot."""
from pathlib import Path
import hashlib
import json
import shutil
import argparse
import re
import subprocess

root=Path(__file__).resolve().parent
research=root.parent.parent
kver=subprocess.check_output(['uname','-r'],text=True).strip()
if kver!='7.3.4-arch1-2':raise SystemExit('kernel changed; rebuild and revalidate before staging')
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--modules',type=Path,required=True)
modules=parser.parse_args().modules.resolve()
source=json.loads((root/'source.json').read_text())
names=['nvidia','nvidia-modeset','nvidia-drm','nvidia-uvm','nvidia-peermem']
for name in names:
 path=modules/f'{name}.ko'
 if subprocess.check_output(['modinfo','-F','vermagic',str(path)],text=True).split()[0]!=kver:
  raise SystemExit(f'vermagic mismatch: {path}')
staging=root/'module-root'
if staging.exists():raise SystemExit('module-root already exists; inspect it instead of overwriting')
target=staging/'lib/modules'/kver;target.mkdir(parents=True)
for path in (Path('/lib/modules')/kver).iterdir():
 if path.name in ['build','source']:continue
 subprocess.run(['cp','-a','--reflink=auto','--no-preserve=ownership',str(path),str(target/path.name)],check=True)
# Remove only copied stock versions of these five modules, never installed files.
for path in target.rglob('*.ko*'):
 plain=path.name.removesuffix('.zst').removesuffix('.xz').removesuffix('.gz')
 if plain in [name+'.ko' for name in names]:path.unlink()
patched=target/'updates/optimus-panel-pairing';patched.mkdir(parents=True)
for name in names:shutil.copy2(modules/f'{name}.ko',patched/f'{name}.ko')
subprocess.run(['depmod','-b',str(staging),kver],check=True)
for name in names:
 resolved=Path(subprocess.check_output(['modinfo','-b',str(staging),'-k',kver,'-F','filename',name],text=True).strip())
 if resolved.resolve()!=(patched/f'{name}.ko').resolve():raise SystemExit(f'wrong staged module resolution: {resolved}')
config=root/'mkinitcpio.conf'
config.write_text(Path('/etc/mkinitcpio.conf').read_text()+'\nMODULES=(nvidia nvidia_modeset nvidia_drm nvidia_uvm "${MODULES[@]}")\n')
image=root/f'initramfs-optimus-panel-pairing-{kver}.img'
if image.exists():raise SystemExit('image already exists; inspect before overwriting')
subprocess.run(['mkinitcpio','--nopost','--moduleroot',str(staging),'--kernel',kver,'--config',str(config),'--generate',str(image)],check=True)
manifest={'kernel':kver,'source':source,'pretest_boot_id':Path('/proc/sys/kernel/random/boot_id').read_text().strip(),'image':str(image),'image_sha256':hashlib.sha256(image.read_bytes()).hexdigest(),'modules':{}}
for name in names:
 path=patched/f'{name}.ko'
 elf=subprocess.check_output(['readelf','-n',str(path)],text=True)
 build_ids=re.findall(r'Build ID: ([0-9a-f]+)',elf)
 if len(build_ids)!=1:raise RuntimeError(f'Expected one ELF build ID in {path}')
 manifest['modules'][name]={'elf_build_id':build_ids[0],'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'bytes':path.stat().st_size,'staged_path':str(path)}
(root/'image-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
print(f'Built local alternate image: {image}',flush=True)
