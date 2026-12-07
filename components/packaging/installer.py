#!/usr/bin/env python3
"""Install a verified component set without changing a running session."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import subprocess
import tarfile
import tempfile
import time

ID=re.compile(r'^[a-zA-Z0-9][a-zA-Z0-9._-]{0,95}$')


def sha(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def relative(value):
    p=PurePosixPath(value)
    if not value or p.is_absolute() or any(x in ('..','.') for x in p.parts) or '\\' in value:
        raise ValueError('Unsafe package path: '+value)
    return p


def read_bundle(bundle):
    m=json.loads((bundle/'manifest.json').read_text())
    if m.get('schema')!=1 or not ID.fullmatch(m.get('version','')):raise ValueError('Invalid release manifest')
    if not isinstance(m.get('components'),dict):raise ValueError('Missing component inventory')
    for name,c in m['components'].items():
        if not ID.fullmatch(name):raise ValueError('Invalid component ID')
        relative(c['archive'])
        if not isinstance(c['files'],dict):raise ValueError('Invalid component inventory')
        for path in c['files']:relative(path)
    return m


def selection(manifest,names):
    chosen=set()
    def add(name,chain):
        if name in chain:raise ValueError('Cyclic component dependency')
        if name not in manifest['components']:raise ValueError('Component unavailable: '+name)
        if name in chosen:return
        for dep in manifest['components'][name].get('requires',[]):add(dep,chain|{name})
        chosen.add(name)
    for name in names:add(name,set())
    owners={}
    for name in sorted(chosen):
        for path in manifest['components'][name]['files']:
            if path in owners:raise ValueError('Components overlap: '+path)
            owners[path]=name
    return sorted(chosen)


def platform_component(manifest):
    name = manifest.get('platform_component')
    if name is not None:
        if name not in manifest['components']:
            raise ValueError('Platform payload is not included in this bundle')
        return name
    candidates = [name for name in manifest['components'] if name.startswith('platform-')]
    if len(candidates) != 1:
        raise ValueError('Select a bundle with one explicit platform payload')
    return candidates[0]


def inspect_host(manifest,sysroot=Path('/')):
    def read(path):
        try:return (sysroot/path.lstrip('/')).read_text().strip()
        except OSError:return None
    expected=manifest['platform'];issues=[]
    actual=dict(vendor=read('/sys/class/dmi/id/sys_vendor'),arch=platform.machine(),product=read('/sys/class/dmi/id/product_name'),bios=read('/sys/class/dmi/id/bios_version'),kernel=platform.release())
    if actual['arch']!=manifest['arch']:issues.append('Architecture does not match this release')
    for field in (('vendor','product','bios') if expected.get('vendor') else ('product','bios')):
        if actual[field]!=expected[field]:issues.append(field+' is not supported by this platform component')
    os_release=read('/etc/os-release') or ''
    actual['distribution']=next((x[3:].strip('"') for x in os_release.splitlines() if x.startswith('ID=')),None)
    if actual['distribution'] not in manifest.get('distributions',['arch']):issues.append('This binary release targets Arch Linux')
    return dict(actual=actual,platform_matches=not issues,issues=issues,
                compositor_support=manifest['compositors'],changes_running_session=False)


def unpack_component(bundle,component,destination):
    archive=bundle/str(relative(component['archive']))
    if sha(archive)!=component['sha256']:raise ValueError('Archive checksum mismatch: '+archive.name)
    seen=set()
    with tarfile.open(archive,'r:gz') as source:
        for member in source:
            path=str(relative(member.name))
            if not member.isfile() or path not in component['files'] or path in seen:
                raise ValueError('Unexpected archive member: '+path)
            record=component['files'][path]
            if member.size!=record['size']:raise ValueError('Unexpected file size: '+path)
            target=destination/path;target.parent.mkdir(parents=True,exist_ok=True)
            with target.open('xb') as f,source.extractfile(member) as incoming:shutil.copyfileobj(incoming,f)
            if sha(target)!=record['sha256']:raise ValueError('File checksum mismatch: '+path)
            target.chmod(record['mode'] & 0o777);seen.add(path)
    if seen!=set(component['files']):raise ValueError('Archive is incomplete')


def atom_json(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_name('.'+path.name+'.new')
    try:
        with temporary.open('w') as f:
            json.dump(value,f,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
        temporary.replace(path)
    finally:temporary.unlink(missing_ok=True)


def verify_release(path,receipt):
    for name,record in receipt['files'].items():
        relative(name)
        if not (path/name).is_file() or (path/name).is_symlink() or sha(path/name)!=record['sha256'] or (path/name).stat().st_mode & 0o777!=record['mode']:
            raise ValueError('Installed file changed: '+name)


def activate(prefix,version):
    if not ID.fullmatch(version):raise ValueError('Invalid release ID')
    target=prefix/'releases'/version
    receipt=json.loads((target/'receipt.json').read_text());verify_release(target,receipt)
    current=prefix/'current'
    if current.exists() and not current.is_symlink():raise ValueError('Current path is not managed by this installer')
    previous=os.readlink(current) if current.is_symlink() else None
    temp=prefix/'.current.new';temp.unlink(missing_ok=True)
    temp.symlink_to(Path('releases')/version)
    try:temp.replace(current)
    finally:temp.unlink(missing_ok=True)
    atom_json(prefix/'activation.json',dict(current=version,previous=previous,activated_at=time.time(),restart_performed=False))


def install(bundle,prefix,components,runtime,shell,check_host=True,backend=None):
    if backend not in (None,'niri','kwin'):raise ValueError('Unsupported compositor backend')
    manifest=read_bundle(bundle);chosen=selection(manifest,components)
    platform_staged=any('runtime/session' in manifest['components'][name]['files'] for name in chosen)
    if check_host:
        host=inspect_host(manifest)
        if not host['platform_matches']:raise ValueError('; '.join(host['issues']))
    prefix.mkdir(parents=True,exist_ok=True)
    with (prefix/'.install.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        releases=prefix/'releases';releases.mkdir(exist_ok=True)
        target=releases/manifest['version']
        if target.exists():raise ValueError('Release already installed; use activate or another version')
        with tempfile.TemporaryDirectory(prefix='.stage-',dir=releases) as d:
            stage=Path(d)
            for name in chosen:unpack_component(bundle,manifest['components'][name],stage)
            if platform_staged:runtime='@release/runtime'
            atom_json(stage/'installation.json',dict(schema=1,backend=backend or manifest.get('default_backend','niri'),telemetry=manifest['platform'].get('telemetry','intel-nvidia'),runtime=runtime,shell=shell,release=manifest['version'],platform_profile=manifest['platform'].get('id')))
            files={k:v for n in chosen for k,v in manifest['components'][n]['files'].items()}
            files['installation.json']=dict(sha256=sha(stage/'installation.json'),size=(stage/'installation.json').stat().st_size,mode=0o644)
            atom_json(stage/'receipt.json',dict(version=manifest['version'],components=chosen,files=files,installed_at=time.time()))
            verify_release(stage,json.loads((stage/'receipt.json').read_text()))
            stage.chmod(0o755)
            os.rename(stage,target)
        activate(prefix,manifest['version'])
    return dict(installed=str(target),components=chosen,active=str(prefix/'current'),running_session_changed=False,
                platform_files_staged=platform_staged,boot_preparation_required=platform_staged)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=('doctor','plan','install','verify','activate','rollback','prepare-boot'))
    parser.add_argument('--bundle',type=Path,default=Path(__file__).resolve().parent)
    parser.add_argument('--prefix',type=Path,default=Path('/opt/optimus-control'))
    parser.add_argument('--components',nargs='+')
    parser.add_argument('--backend',choices=('niri','kwin'))
    parser.add_argument('--runtime',default='/opt/optimus-manual')
    parser.add_argument('--shell',choices=('none','noctalia'),default='none')
    parser.add_argument('--version')
    parser.add_argument('--apply',action='store_true',help='Write the boot plan; does not reboot')
    parser.add_argument('--prepare-platform',action='store_true',help='Install the platform payload and prepare an alternate GRUB entry')
    args=parser.parse_args();bundle=args.bundle.resolve();prefix=args.prefix.resolve()
    if args.command in ('doctor','plan'):
        m=read_bundle(bundle);result=inspect_host(m)
        result.update(version=m['version'],components=selection(m,args.components or m['default_components']),prefix=str(prefix),runtime=args.runtime)
    elif args.command=='install':
        components=list(args.components or read_bundle(bundle)['default_components'])
        if args.prepare_platform:components.append(platform_component(read_bundle(bundle)))
        result=install(bundle,prefix,components,args.runtime,args.shell,backend=args.backend)
        if args.prepare_platform:
            from platform_boot import prepare
            try:result['boot']=prepare(prefix,apply=True)
            except BaseException:
                previous=json.loads((prefix/'activation.json').read_text()).get('previous')
                if previous:activate(prefix,Path(previous).name)
                else:(prefix/'current').unlink(missing_ok=True)
                raise
        if prefix==Path('/opt/optimus-control'):
            from integrate import desktop
            result['desktop']=desktop(prefix)
    elif args.command=='prepare-boot':
        from platform_boot import prepare
        result=prepare(prefix,apply=args.apply)
    elif args.command=='verify':
        target=(prefix/'current').resolve();receipt=json.loads((target/'receipt.json').read_text());verify_release(target,receipt)
        result=dict(verified=True,release=receipt['version'])
    elif args.command=='activate':
        if not args.version:raise ValueError('Provide --version')
        activate(prefix,args.version);result=dict(activated=args.version,restart_performed=False)
    else:
        record=json.loads((prefix/'activation.json').read_text());previous=record.get('previous')
        if not previous or not previous.startswith('releases/'):raise ValueError('No previous release available')
        version=previous.removeprefix('releases/');activate(prefix,version)
        result=dict(activated=version,restart_performed=False)
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    try:main()
    except Exception as error:raise SystemExit(str(error))
