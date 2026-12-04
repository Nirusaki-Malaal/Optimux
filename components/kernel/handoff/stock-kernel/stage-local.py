#!/usr/bin/env python3
"""Stage a local module-only boot candidate without changing default modules."""
import argparse
import hashlib
import json
import platform
import sys
from pathlib import Path
import re
import shutil
import subprocess

HERE=Path(__file__).resolve().parent
REPO=HERE.parents[3]
SOURCE=REPO if (REPO/'components/policy').is_dir() else HERE.parents[1]
POLICY=SOURCE/'components/policy' if (SOURCE/'components/policy').is_dir() else SOURCE/'policy'
sys.path.insert(0,str(POLICY))
from platform_profiles import load_profile, matches_dmi, firmware_matches


def sha(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix',type=Path,required=True)
    parser.add_argument('--niri',type=Path,required=True)
    parser.add_argument('--kernel',default=platform.release())
    parser.add_argument('--kernel-image',type=Path,default=Path('/boot/vmlinuz-linux'))
    parser.add_argument('--modules',type=Path,required=True,help='JSON object mapping module names to built .ko paths')
    parser.add_argument('--platform-profile',type=Path,required=True)
    args=parser.parse_args()
    hardware=load_profile(args.platform_profile)
    if not matches_dmi(hardware) or not firmware_matches(hardware):raise ValueError('Hardware/firmware profile mismatch')
    kernel_release=args.kernel
    if not re.fullmatch(r'[A-Za-z0-9_.+-]+',kernel_release):raise ValueError('Invalid kernel release')
    prefix=args.prefix.resolve()
    if prefix.exists():raise SystemExit('Candidate destination already exists')
    kernel=args.kernel_image.resolve(strict=True)
    before=sha(kernel)
    inventory=json.loads(args.modules.read_text())
    required={'optimus_registry','drm_handoff','drm_handoff_control','i915',
              'nvidia','nvidia-modeset','nvidia-drm','nvidia-uvm'}
    if not required <= inventory.keys():raise ValueError('Module inventory is incomplete')
    if any(not re.fullmatch(r'[A-Za-z0-9_-]+',name) for name in inventory):raise ValueError('Invalid module name')
    sources={name:Path(value['path'] if isinstance(value,dict) else value).resolve(strict=True)
             for name,value in inventory.items()}
    nvidia_version=subprocess.check_output(['modinfo','-F','version',str(sources['nvidia'])],text=True).strip()
    for name,path in sources.items():
        version=subprocess.check_output(['modinfo','-F','vermagic',str(path)],text=True).split()[0]
        if version!=kernel_release:raise ValueError('Module kernel mismatch: '+name)
        if name.startswith('nvidia') and subprocess.check_output(['modinfo','-F','version',str(path)],text=True).strip()!=nvidia_version:
            raise ValueError('NVIDIA module version mismatch: '+name)
    original=Path('/usr/lib/modules')/kernel_release
    module_root=prefix/'module-root'
    modules=module_root/'usr/lib/modules'/kernel_release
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
    subprocess.run(['depmod','-b',str(module_root),'-e','-F',str(original/'build/System.map'),kernel_release],check=True)
    for name in sources:
        chosen=subprocess.check_output(['modinfo','-b',str(module_root),'-k',kernel_release,'-n',name],text=True).strip()
        if Path(chosen).resolve()!=(staged/(name+'.ko')).resolve():
            raise ValueError('Candidate module was not selected: '+name+' '+chosen)
    (prefix/'runtime/bin').mkdir(parents=True)
    (prefix/'bin').symlink_to('runtime/bin',target_is_directory=True)
    shutil.copy2(args.niri,prefix/'bin/niri')
    manifest=dict(schema=1,kernel=kernel_release,nvidia_version=nvidia_version,niri_sha256=sha(prefix/'bin/niri'),
        kernel_image=str(kernel),kernel_sha256=before,kernel_image_recompiled=False,
        compositor_locally_recompiled=False,use_system_graphics_libraries=True,
        modules=records,host_modules_replaced=False,boot_entry_installed=False,
        hardware_switch_verified=False)
    runtime=prefix/'runtime'
    assert sha(runtime/'bin/niri')==manifest['niri_sha256']
    project=SOURCE
    boot=project/'tools/boot' if (project/'tools/boot').is_dir() else project/'boot-test'
    shell=project/'components/shells/noctalia' if (project/'components/shells/noctalia').is_dir() else project/'tools/noctalia-panel'
    helper=boot/'manual-stack/runtime/bin/switch-test'
    shutil.copy2(helper,runtime/'bin/switch-test')
    for path in (runtime/'bin').iterdir():path.chmod(0o755)
    plugins=runtime/'plugins/noctalia';plugins.mkdir(parents=True)
    for name in ['launch.py','restart-after-exit.py']:
        shutil.copy2(shell/name,plugins/name)
    required={name:record for name,record in records.items() if name not in ('kvmgt','nvidia-peermem')}
    runtime_manifest=dict(kernel=kernel_release,nvidia_version=nvidia_version,
        niri_sha256=sha(runtime/'bin/niri'),use_system_graphics_libraries=True,
        kernel_modules={},hardware_switch_verified=False)
    (runtime/'manifest.json').write_text(json.dumps(runtime_manifest,indent=2)+'\n')
    (runtime/'stack-manifest.json').write_text(json.dumps(dict(kernel=kernel_release,modules=required,fbdev_disabled=True),indent=2)+'\n')
    session=(boot/'manual-stack/runtime/session').read_text()
    session=session.replace('Select the Optimus manual test kernel before using this session.', 'Boot the matching Optimux module-test entry before using this session.')
    start=session.index("    library = ROOT / 'package-root/usr/lib'")
    end=session.index("    os.environ['XDG_CURRENT_DESKTOP']",start)
    session=session[:start]+"    os.environ['OPTIMUX_PLATFORM_PROFILE'] = str(ROOT / 'platform-profile.json')\n"+session[end:]
    (runtime/'session').write_text(session);(runtime/'session').chmod(0o755)
    for directory in (prefix,runtime):
        (directory/'platform-profile.json').write_text(json.dumps(hardware,indent=2)+'\n')
    manifest['platform_profile']=hardware['id']
    manifest['runtime']=str(runtime)
    (prefix/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    from runtime_metadata import validate_runtime
    validate_runtime(prefix,manifest)
    assert before==sha(kernel)
    print(json.dumps(dict(prefix=str(prefix),modules=len(records),kernel_unchanged=True,
                          default_modules_unchanged=True,boot_entry_installed=False)))


if __name__=='__main__':main()
