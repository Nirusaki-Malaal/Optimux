#!/usr/bin/env python3
"""Build local pre-release archives from explicit, already-built artifacts."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import shutil
import stat
import sys
import tarfile
from installer import ID,sha


def build(source,output,version,gui,x11,nvml,runtime=None,platform_root=None,boot_image=None,kernel_image=None,reuse=None,profile_path=None):
    if not ID.fullmatch(version):raise ValueError('Invalid release version')
    modular = (source/'components/policy').is_dir()
    policy = source/'components/policy' if modular else source/'policy'
    release = source/'components/packaging' if modular else source/'release'
    platforms = source/'components/platforms' if modular else source/'platforms'
    shell = source/'components/shells/noctalia' if modular else source/'tools/noctalia-panel'
    switch_helper = source/'tools/boot/manual-stack/runtime/bin/switch-test' if modular else source/'boot-test/manual-stack/runtime/bin/switch-test'
    default_config = source/'components/compositors/niri/default-config.kdl' if modular else source/'niri-upstream/resources/default-config.kdl'
    component_docs = source/'docs/components.md' if modular else source/'COMPONENTS.md'
    icon = source/'assets/optimux-3d.png' if modular else release/'ci/assets/optimux-3d.png'
    sys.path.insert(0, str(policy))
    from platform_profiles import load_profile
    if profile_path is None:
        candidates = sorted((platforms/'profiles').glob('*.json'))
        if len(candidates) != 1:
            raise ValueError('Choose --platform-profile explicitly')
        profile_path = candidates[0]
    hardware = load_profile(profile_path)
    platform_id = hardware['id']
    platform_component = 'platform-' + platform_id
    profile_component = 'profile-' + platform_id
    output.mkdir(parents=True,exist_ok=False)
    (output/'components').mkdir()
    for name in ('installer.py','install.sh','platform_boot.py','integrate.py'):shutil.copy2(release/name,output/name)
    (output/'install.sh').chmod(0o755)
    inventory={};owners={}
    cached=json.loads((reuse/'manifest.json').read_text())['components'] if reuse else {}
    def component(name,files,requires=()):
        records={};path=output/'components'/(name+'.tar.gz')
        for target,value in sorted(files.items()):
            if isinstance(value,bytes):digest=hashlib.sha256(value).hexdigest();size=len(value);mode=0o644
            else:
                value=Path(value);digest=sha(value);size=value.stat().st_size;mode=stat.S_IMODE(value.stat().st_mode)&0o777
            if target.startswith(('bin/','libexec/')):mode=0o755
            records[target]=dict(sha256=digest,size=size,mode=mode)
        if name in cached and cached[name]['files']==records and cached[name].get('requires',[])==list(requires):
            previous=reuse/cached[name]['archive']
            if sha(previous)!=cached[name]['sha256']:raise ValueError('Cached archive changed')
            if set(files)&set(owners):raise ValueError('Duplicate component file')
            owners.update({x:name for x in files});shutil.copy2(previous,path)
            inventory[name]=dict(cached[name]);return
        with tarfile.open(path,'w:gz',compresslevel=1) as archive:
            for target,value in sorted(files.items()):
                if target in owners:raise ValueError('Duplicate component file: '+target)
                owners[target]=name
                if isinstance(value,bytes):data=value;mode=0o644
                else:
                    value=Path(value)
                    if not value.is_file():raise ValueError('Missing build input: '+str(value))
                    data=value.read_bytes();mode=stat.S_IMODE(value.stat().st_mode)&0o777
                if target.startswith(('bin/','libexec/')):mode=0o755
                entry=tarfile.TarInfo(target);entry.size=len(data);entry.mode=mode;entry.mtime=0
                archive.addfile(entry,io.BytesIO(data))
                if hashlib.sha256(data).hexdigest()!=records[target]['sha256']:raise ValueError('Build input changed during packaging: '+target)
        inventory[name]=dict(archive=str(path.relative_to(output)),sha256=sha(path),requires=list(requires),files=records)
    core={}
    for name in ('handoff_capabilities.py','session_backend.py','terminal.py','terminal_views.py','power_status.py','engine.py','observations.py','processes.py','platform_profiles.py','constants.py','runtime.py','service.py','contracts.py','workloads.py','x11.py','backend_cli.py','event_proxy.py','plugins.py'):
        core['policy/'+name]=policy/name
    core['policy/adapters/__init__.py']=policy/'adapters/__init__.py'
    core['libexec/system-session']=source/'tools/system/session.py'
    core['libexec/switch-helper']=switch_helper
    core['bin/optimus-control']=release/'launcher.py'
    core['bin/optimux']=release/'terminal_launcher.py'
    core['bin/optimus-policy']=release/'policy_launcher.py'
    core['bin/optimus-session']=release/'session.py'
    core['share/niri-default.kdl']=default_config
    core['policy/sensors/__init__.py']=policy/'sensors/__init__.py'
    core['policy/hardware_check.py']=policy/'hardware_check.py'
    for reference in sorted((platforms/'reference').glob('*.json')):
        core['share/compatibility/'+reference.name]=reference
    core['share/doc/COMPONENTS.md']=component_docs
    core['share/doc/POLICY.md']=policy/'README.md'
    component('policy-core',core)
    component('adapter-niri',{'policy/adapters/niri.py':policy/'adapters/niri.py','policy/adapters/niri_executor.py':policy/'adapters/niri_executor.py',
        'policy/adapters/niri_session.py':policy/'adapters/niri_session.py',
        'policy/confirm_report.py':policy/'confirm_report.py','policy/confirm_roundtrip.py':policy/'confirm_roundtrip.py',
        'manifests/adapters/niri.json':b'{"id":"niri","api_version":1,"module":"adapters.niri"}\n'},['policy-core'])
    component('adapter-kwin',{'policy/adapters/kwin.py':policy/'adapters/kwin.py',
        'policy/adapters/kwin_manual.py':policy/'adapters/kwin_manual.py',
        'manifests/adapters/kwin.json':b'{"id":"kwin","api_version":1,"module":"adapters.kwin"}\n'},['policy-core'])
    component('telemetry-intel-nvidia',{'policy/sensors/intel_nvidia.py':policy/'sensors/intel_nvidia.py',
        'policy/nvml_probe.py':policy/'nvml_probe.py',
        'vendor/pynvml.py':nvml/'pynvml.py',
        'manifests/sensors/intel-nvidia.json':b'{"id":"intel-nvidia","api_version":1,"module":"sensors.intel_nvidia"}\n'},['policy-core'])
    component('x11-provenance',{'libexec/x11-probe':x11},['policy-core'])
    component('gui',{'bin/optimus-control-gui':gui,'share/icons/optimux.png':icon},['policy-core'])
    component('update-queue',{'libexec/update-queue':release/'updates.py',
        'share/rebuild-recipes.json':release/'rebuild-recipes.json',
        **{'share/integration/'+name:release/'integration'/name for name in ('95-optimus-control.hook','optimus-rebuild.service','optimus-rebuild.timer','optimus-build.conf')}},['policy-core'])
    shell_files={}
    for name in ('launch.py','restart-after-exit.py'):
        shell_files['plugins/noctalia/'+name]=shell/name
    component('shell-noctalia',shell_files,['adapter-niri'])
    profile=dict(id=platform_id,product=hardware['dmi']['product'],bios=hardware['dmi']['bios'],vendor=hardware['dmi']['vendor'],status='experimental',
                 telemetry=hardware.get('telemetry','intel-nvidia'),kernel=None,driver=None,requires_existing_runtime=True)
    if runtime:
        manifest=json.loads((runtime/'manifest.json').read_text());stack=json.loads((runtime/'stack-manifest.json').read_text())
        manifest['runtime']='.';manifest['helper_sha256']=sha(switch_helper)
        stack.pop('physical_handoffs',None);stack.pop('installed',None);stack['module_root']='@platform/modules'
        for name,record in stack['modules'].items():record['path']='@platform/modules/'+name+'.ko'
        if 'predator_sense' in stack:stack['predator_sense']['path']='@platform/modules/predatrix_sense.ko'
        profile.update(kernel=manifest['kernel'],driver=manifest['nvidia_version'],module_build_ids={k:v['elf_build_id'] for k,v in stack['modules'].items()},compositor_sha256=manifest['niri_sha256'],requires_existing_runtime=False)
        adapter_files={'runtime/bin/niri':runtime/'bin/niri'}
        component('compositor-niri',adapter_files,['adapter-niri'])
        drivers={}
        for path in sorted((runtime/'package-root').rglob('*')):
            if path.is_file():drivers['runtime/package-root/'+str(path.relative_to(runtime/'package-root'))]=path
        for path in sorted((runtime/'gbm').glob('*')):
            if path.is_file():drivers['runtime/gbm/'+path.name]=path
        component('driver-nvidia',drivers)
        platform_files={'runtime/session':runtime/'session','runtime/bin/switch-test':switch_helper,
            'runtime/manifest.json':(json.dumps(manifest,indent=2)+'\n').encode(),
            'runtime/stack-manifest.json':(json.dumps(stack,indent=2)+'\n').encode()}
        for name in ('launch.py','restart-after-exit.py'):platform_files['runtime/plugins/noctalia/'+name]=shell/name
        if platform_root:
            if not boot_image or not kernel_image:raise ValueError('Platform modules require kernel and initramfs inputs')
            platform_files['kernel/initramfs.img']=boot_image;platform_files['kernel/vmlinuz']=kernel_image
            modules=platform_root/'lib/modules'/manifest['kernel']
            for path in sorted(modules.rglob('*')):
                if path.is_file() and not any(x in ('build','source') for x in path.relative_to(modules).parts):
                    platform_files['kernel/modules/'+manifest['kernel']+'/'+str(path.relative_to(modules))]=path
        component(platform_component,platform_files,['driver-nvidia','compositor-niri','shell-noctalia','telemetry-intel-nvidia','x11-provenance'])
    component(profile_component,{'manifests/profiles/'+platform_id+'.json':(json.dumps(profile,indent=2)+'\n').encode(),
        'share/platforms/'+platform_id+'.json':(json.dumps(hardware,indent=2)+'\n').encode()},['telemetry-intel-nvidia','x11-provenance'])
    result=dict(schema=1,version=version,channel='alpha',arch='x86_64',distributions=['arch'],components=inventory,
                platform=profile,compositors=dict(niri='implemented',kwin='experimental observation',mutter='not implemented'),
                default_backend='niri',platform_component=platform_component,default_components=['gui','adapter-niri','adapter-kwin',profile_component,'shell-noctalia','update-queue'],
                automatic_switching_enabled_on_install=False,checksum_authentication='local bundle checksums; no publisher signature')
    (output/'manifest.json').write_text(json.dumps(result,indent=2)+'\n')
    shutil.copy2(release/'README.md',output/'README.md')
    entries=[p for p in output.rglob('*') if p.is_file()]
    (output/'SHA256SUMS').write_text(''.join(sha(p)+'  '+str(p.relative_to(output))+'\n' for p in sorted(entries)))
    return dict(bundle=str(output),components=list(inventory),archive_bytes=sum((output/v['archive']).stat().st_size for v in inventory.values()))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--version',default='0.1.0-alpha.1')
    p.add_argument('--gui',type=Path,required=True);p.add_argument('--x11',type=Path,required=True);p.add_argument('--nvml',type=Path,required=True)
    p.add_argument('--runtime',type=Path);p.add_argument('--platform-root',type=Path);p.add_argument('--boot-image',type=Path);p.add_argument('--kernel-image',type=Path)
    p.add_argument('--reuse',type=Path)
    p.add_argument('--platform-profile',type=Path)
    a=p.parse_args()
    print(json.dumps(build(Path(__file__).resolve().parents[2],a.output,a.version,a.gui,a.x11,a.nvml,a.runtime,a.platform_root,a.boot_image,a.kernel_image,a.reuse,a.platform_profile),indent=2))
