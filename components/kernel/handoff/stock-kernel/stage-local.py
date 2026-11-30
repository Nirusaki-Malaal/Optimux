#!/usr/bin/env python3
"""Stage a local module-only boot candidate without changing default modules."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess

HERE=Path(__file__).resolve().parent
CACHE=Path('/home/nirusaki/.cache/optimus-research/stock-compat')
KERNEL='7.3.6-arch1-1'


def sha(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix',type=Path,required=True)
    parser.add_argument('--niri',type=Path,required=True)
    args=parser.parse_args()
    prefix=args.prefix.resolve()
    if prefix.exists():raise SystemExit('Candidate destination already exists')
    kernel=Path('/boot/vmlinuz-linux')
    before=sha(kernel)
    sources={
        'optimus_registry':HERE/'optimus_registry.ko',
        'drm_handoff':CACHE/'core-stock-7.3.6/drm_handoff.ko',
        'drm_handoff_control':CACHE/'core-stock-7.3.6/drm_handoff_control.ko',
        'i915':CACHE/'linux-7.3.6/drivers/gpu/drm/i915/i915.ko',
        'kvmgt':CACHE/'linux-7.3.6/drivers/gpu/drm/i915/kvmgt.ko',
    }
    for name in ['nvidia','nvidia-modeset','nvidia-drm','nvidia-uvm','nvidia-peermem']:
        sources[name]=CACHE/'nvidia-620.73.04/kernel-open'/(name+'.ko')
    for name,path in sources.items():
        version=subprocess.check_output(['modinfo','-F','vermagic',str(path)],text=True).split()[0]
        if version!=KERNEL:raise ValueError('Module kernel mismatch: '+name)
    original=Path('/usr/lib/modules')/KERNEL
    module_root=prefix/'module-root'
    modules=module_root/'usr/lib/modules'/KERNEL
    modules.mkdir(parents=True)
    (module_root/'lib').symlink_to('usr/lib',target_is_directory=True)
    # Use real files: absolute module symlinks become self-links in initramfs.
    for path in original.rglob('*'):
        rel=path.relative_to(original)
        if rel.parts[0] in ('build','source') or not path.is_file():continue
        target=modules/rel
        target.parent.mkdir(parents=True,exist_ok=True)
        if re.search(r'\.ko(?:\.(?:zst|xz|gz))?$',path.name):
            shutil.copy2(path,target)
        elif len(rel.parts)==1 and path.name.startswith('modules.'):
            shutil.copy2(path,target)
    staged=modules/'updates/optimux'
    staged.mkdir(parents=True)
    records={}
    for name,source in sources.items():
        target=staged/(name+'.ko')
        shutil.copy2(source,target)
        subprocess.run(['strip','--strip-debug',str(target)],check=True)
        note=subprocess.check_output(['readelf','-n',str(target)],text=True)
        build_id=re.search(r'Build ID: ([a-f0-9]+)',note).group(1)
        records[name]=dict(path=str(target),sha256=sha(target),elf_build_id=build_id)
    subprocess.run(['depmod','-b',str(module_root),'-e','-F',str(original/'build/System.map'),KERNEL],check=True)
    for name in sources:
        chosen=subprocess.check_output(['modinfo','-b',str(module_root),'-k',KERNEL,'-n',name],text=True).strip()
        if Path(chosen).resolve()!=(staged/(name+'.ko')).resolve():
            raise ValueError('Candidate module was not selected: '+name+' '+chosen)
    (prefix/'runtime/bin').mkdir(parents=True)
    (prefix/'bin').symlink_to('runtime/bin',target_is_directory=True)
    shutil.copy2(args.niri,prefix/'bin/niri')
    manifest=dict(schema=1,kernel=KERNEL,nvidia_version='620.73.04',niri_sha256=sha(prefix/'bin/niri'),
        kernel_image=str(kernel),kernel_sha256=before,kernel_image_recompiled=False,
        compositor_locally_recompiled=False,use_system_graphics_libraries=True,
        modules=records,host_modules_replaced=False,boot_entry_installed=False,
        hardware_switch_verified=False)
    runtime=prefix/'runtime'
    assert sha(runtime/'bin/niri')==manifest['niri_sha256']
    project=HERE.parents[1]
    helper=project/'boot-test/manual-stack/runtime/bin/switch-test'
    shutil.copy2(helper,runtime/'bin/switch-test')
    for path in (runtime/'bin').iterdir():path.chmod(0o755)
    plugins=runtime/'plugins/noctalia';plugins.mkdir(parents=True)
    for name in ['launch.py','restart-after-exit.py']:
        shutil.copy2(project/'tools/noctalia-panel'/name,plugins/name)
    required={name:record for name,record in records.items() if name not in ('kvmgt','nvidia-peermem')}
    runtime_manifest=dict(kernel=KERNEL,nvidia_version='620.73.04',
        niri_sha256=sha(runtime/'bin/niri'),use_system_graphics_libraries=True,
        kernel_modules={},hardware_switch_verified=False)
    (runtime/'manifest.json').write_text(json.dumps(runtime_manifest,indent=2)+'\n')
    (runtime/'stack-manifest.json').write_text(json.dumps(dict(kernel=KERNEL,modules=required,fbdev_disabled=True),indent=2)+'\n')
    session=(project/'boot-test/manual-stack/runtime/session').read_text()
    session=session.replace('Select the Optimus manual test kernel before using this session.', 'Boot the matching Optimux module-test entry before using this session.')
    start=session.index("    library = ROOT / 'package-root/usr/lib'")
    end=session.index("    os.environ['XDG_CURRENT_DESKTOP']",start)
    session=session[:start]+"    # This module set matches the installed system graphics libraries.\n"+session[end:]
    (runtime/'session').write_text(session);(runtime/'session').chmod(0o755)
    manifest['runtime']=str(runtime)
    (prefix/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    assert before==sha(kernel)
    print(json.dumps(dict(prefix=str(prefix),modules=len(records),kernel_unchanged=True,
                          default_modules_unchanged=True,boot_entry_installed=False)))


if __name__=='__main__':main()
