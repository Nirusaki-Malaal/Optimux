"""Download verified userspace components and keep the running session intact."""
import hashlib
import fcntl
from contextlib import contextmanager
import sys
import time
import urllib.error
import json
import os
from pathlib import Path, PurePosixPath
import platform
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
import compositors
import dependencies
import modules
import host
import threading

ROOT=Path(__file__).resolve().parents[1]
REPOSITORY='Nirusaki-Malaal/Optimux'


def sha(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def inspect():
    try:distro=platform.freedesktop_os_release().get('ID','unknown')
    except OSError:distro='unknown'
    runtime=None
    runtime_issues=[]
    choices=[Path('/opt/optimux/system/runtime/manifest.json')]
    choices+=sorted(Path('/opt/optimux').glob('stock-*/runtime/manifest.json'),reverse=True)
    choices.append(Path('/opt/optimus-manual/manifest.json'))
    for file in choices:
        try:
            record=json.loads(file.read_text())
            launcher=file.parent/'session'
            if record['kernel']==platform.release() and launcher.is_file() and launcher.stat().st_uid==0 and not launcher.stat().st_mode&0o022:
                result=subprocess.run([sys.executable,'-c',"import runpy,sys;runpy.run_path(sys.argv[1])['verify']()",str(launcher)],capture_output=True,text=True,timeout=5)
                if result.returncode==0:runtime=file.parent;break
                runtime_issues.append(result.stderr.strip() or result.stdout.strip() or 'Runtime verification failed')
        except (OSError,KeyError,ValueError,subprocess.SubprocessError):continue
    supported=sys.platform=='linux' and platform.machine()=='x86_64'
    return dict(distribution=distro,architecture=platform.machine(),kernel=platform.release(),
                runtime=str(runtime) if runtime else None,supported=supported,package_manager=host.manager(),boot_tool=host.boot_tool(),
                compositor=compositors.detect(query=subprocess.run),runtime_issues=[] if runtime else runtime_issues,
                github_cli_available=bool(shutil.which('gh')),
                kernel_rebuild=False,automatic_switching_enabled=False)


def catalog():
    return json.loads((ROOT/'installer/catalog.json').read_text())


def download_process(command,target,notify,inactivity=60,total=900):
    with tempfile.TemporaryFile() as output,tempfile.TemporaryFile() as errors:
        process=subprocess.Popen(command,stdout=output,stderr=errors)
        start=last_progress=last_notice=time.monotonic();size=0
        try:
            while process.poll() is None:
                now=time.monotonic()
                current=target.stat().st_size if target.exists() else 0
                if current!=size:size=current;last_progress=now
                if now-last_notice>=1:
                    notify('download',f'Downloaded {size/1048576:.1f} MiB');last_notice=now
                if now-last_progress>inactivity or now-start>total:
                    raise RuntimeError('Download stalled or exceeded its time limit; retry the installation')
                time.sleep(.1)
            errors.seek(0)
            if process.returncode:raise RuntimeError(errors.read().decode(errors='replace').strip() or 'GitHub download failed')
        finally:
            if process.poll() is None:
                process.terminate()
                try:process.wait(timeout=5)
                except subprocess.TimeoutExpired:process.kill();process.wait()


def fetch(asset, cache, notify):
    record = catalog()['assets'][asset]
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / asset
    if target.is_file() and sha(target) == record['sha256']:
        notify('verify', 'Verified cached ' + asset)
        return target
    notify('download', 'Downloading ' + asset)
    with tempfile.TemporaryDirectory(prefix='.download-', dir=cache) as directory:
        temporary = Path(directory) / asset
        authenticated = shutil.which('gh') and subprocess.run(
            ['gh', 'auth', 'status'], capture_output=True,timeout=15).returncode == 0
        if authenticated:
            download_process(['gh', 'release', 'download', catalog()['tag'], '--repo', REPOSITORY,
                              '--pattern', asset, '--dir', directory, '--clobber'],temporary,notify)
        else:
            token = os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN')
            headers = {'Accept': 'application/vnd.github+json', 'User-Agent': 'Optimux-installer'}
            if token:
                headers['Authorization'] = 'Bearer ' + token
                request = urllib.request.Request(
                    f'https://api.github.com/repos/{REPOSITORY}/releases/tags/{catalog()["tag"]}', headers=headers)
                with urllib.request.urlopen(request, timeout=30) as response:
                    release = json.load(response)
                matches = [item['url'] for item in release['assets'] if item['name'] == asset]
                if len(matches) != 1:
                    raise RuntimeError('Release asset is missing: ' + asset)
                url = matches[0]
                headers['Accept'] = 'application/octet-stream'
            else:
                url = f'https://github.com/{REPOSITORY}/releases/download/{catalog()["tag"]}/{asset}'
            authorization = headers.pop('Authorization', None)
            request = urllib.request.Request(url, headers=headers)
            if authorization:
                request.add_unredirected_header('Authorization', authorization)
            for attempt in range(3):
                try:
                    with urllib.request.urlopen(request, timeout=60) as response, temporary.open('wb') as output:
                        last_notice=time.monotonic();started=last_notice
                        while True:
                            chunk=response.read(65536)
                            if not chunk:break
                            output.write(chunk)
                            if time.monotonic()-last_notice>=1:
                                notify('download',f'Downloaded {output.tell()/1048576:.1f} MiB');last_notice=time.monotonic()
                            if time.monotonic()-started>900:raise TimeoutError('Download time limit exceeded')
                    break
                except (urllib.error.URLError,TimeoutError,ConnectionError) as error:
                    retryable=not isinstance(error,urllib.error.HTTPError) or error.code in (408,429) or error.code>=500
                    if not retryable or attempt==2:raise RuntimeError('Download failed for '+asset+': '+str(error)) from error
                    notify('download','Connection interrupted; retrying '+asset)
                    time.sleep(.5*(attempt+1))
        if sha(temporary) != record['sha256']:
            raise ValueError('Checksum mismatch: ' + asset)
        temporary.replace(target)
    notify('verify', 'Verified ' + asset)
    return target


def extract_bundle(archive, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.extract-', dir=destination.parent) as directory:
        stage = Path(directory) / 'payload'
        stage.mkdir()
        with tarfile.open(archive, 'r:gz') as tar:
            for item in tar:
                path = PurePosixPath(item.name)
                if path.is_absolute() or '..' in path.parts or item.issym() or item.islnk():
                    raise ValueError('Unsafe release archive member')
                if not item.isdir() and not item.isfile():
                    raise ValueError('Unexpected archive member')
                tar.extract(item, stage, filter='data')
        roots = list(stage.glob('*/manifest.json'))
        if len(roots) != 1:
            raise ValueError('Missing control bundle manifest')
        root = roots[0].parent.name
        stage.rename(destination)
    return destination / root


def _install(selected,prefix,notify,desktop=True):
    if not selected or set(selected) - {'control', 'niri'}:
        raise ValueError('Select at least one available component')
    system=inspect()
    if not system['supported'] or system.get('distribution','arch')!='arch':raise RuntimeError('This binary release requires Arch Linux x86-64; source builds use host capabilities')
    if 'control' in selected and not system['runtime']:
        raise RuntimeError('Control requires an existing compatible Optimux runtime')
    cache=prefix/'cache';cache.mkdir(parents=True,exist_ok=True)
    completed=[]
    if 'niri' in selected:
        component=catalog()['components']['niri']
        archive=fetch(component['asset'],cache,notify)
        notify('install','Installing prebuilt niri')
        command=['python3',str(ROOT/'components/compositors/niri/install.py'),str(archive),
                 '--sha256',catalog()['assets'][component['asset']]['sha256'],
                 '--prefix',str(prefix/'niri')]
        result=subprocess.run(command,capture_output=True,text=True)
        if result.returncode:raise RuntimeError(result.stderr.strip() or 'Niri installation failed')
        completed.append('Prebuilt niri installed; current session unchanged')
    if 'control' in selected:
        component=catalog()['components']['control']
        archive=fetch(component['asset'],cache,notify)
        folder=Path(tempfile.mkdtemp(prefix='.control-bundle-',dir=cache))
        try:bundle=extract_bundle(archive,folder/'payload')
        except BaseException:
            shutil.rmtree(folder);raise
        target=prefix/'control'
        version=catalog()['control_version']
        receipt=target/'releases'/version/'receipt.json'
        action='activate' if receipt.exists() else 'install'
        notify('install','Installing GUI and policy')
        command=['python3',str(bundle/'installer.py'),action,'--bundle',str(bundle),
                 '--prefix',str(target),'--runtime',system['runtime'],'--shell','noctalia']
        if action=='activate':command.extend(['--version',version])
        try:result=subprocess.run(command,capture_output=True,text=True)
        finally:shutil.rmtree(folder)
        if result.returncode:raise RuntimeError(result.stderr.strip() or 'Control installation failed')
        if desktop:
            install_desktop(target)
        completed.append('GUI and policy installed; Auto remains unchanged')
    notify('done','Installation complete')
    return completed


@contextmanager
def operation_lock(prefix):
    prefix=Path(prefix).expanduser().absolute()
    prefix.mkdir(parents=True,exist_ok=True)
    fd=os.open(prefix/'.install.lock',os.O_WRONLY|os.O_CREAT|os.O_CLOEXEC|os.O_NOFOLLOW,0o600)
    try:
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise RuntimeError('Another Optimux installer is using this prefix')
        yield prefix
    finally:os.close(fd)


def install(selected,prefix,notify,desktop=True):
    if not selected or set(selected)-{'control','niri'}:raise ValueError('Select at least one available component')
    system=inspect()
    if not system['supported'] or system.get('distribution','arch')!='arch':raise RuntimeError('This binary release requires Arch Linux x86-64; source builds use host capabilities')
    if 'control' in selected and not system['runtime']:raise RuntimeError('Control requires an existing compatible Optimux runtime')
    with operation_lock(prefix) as prefix:return _install(selected,prefix,notify,desktop)


def rollback(prefix):
    with operation_lock(prefix) as prefix:
        command=['python3',str(ROOT/'components/packaging/installer.py'),'rollback','--prefix',str(prefix/'control')]
        result=subprocess.run(command,capture_output=True,text=True,timeout=60)
        if result.returncode:raise RuntimeError(result.stderr.strip() or 'No verified previous release is available')
        return 'Previous control release selected. Running session unchanged.'


def plan(selected=None, *, source=False, compositor='auto', system=None):
    system = inspect() if system is None else system
    chosen = set(selected or ())
    if selected is not None and not chosen:raise ValueError('Select at least one component')
    if 'all' in chosen:
        chosen.remove('all');chosen.update(('control','compositor','modules'))
    if chosen - {'control','compositor','niri','kwin','modules'}:
        raise ValueError('Unknown installer component')
    requested = compositor
    explicit = chosen & {'niri','kwin'}
    if len(explicit) > 1:
        raise ValueError('Select one compositor per installation')
    if explicit:
        name = next(iter(explicit))
        if requested not in ('auto',name):
            raise ValueError('Compositor option conflicts with the selected component')
        requested = name
    detected = system.get('compositor',{})
    name = requested if requested != 'auto' else detected.get('id')
    problem = None
    if not name:
        problem = 'Compositor is ambiguous. Use --compositor niri or --compositor kwin.'
    if explicit or 'compositor' in chosen:
        chosen.difference_update(explicit);chosen.add('compositor')
        if source:chosen.add('control')
    module_plan=modules.inspect(ROOT) if source else {'available':False,'issues':['Select source mode for DKMS installation'],'packages':[]}
    if source and chosen & {'control','compositor'} and not system.get('runtime'):
        chosen.update(('modules','compositor','control'))
    items = {}
    for key in ('control','compositor','modules'):
        issues = []
        if not system['supported']:issues.append('Supported host: Linux x86-64')
        if not source and system.get('distribution','arch')!='arch':issues.append('Prebuilt release targets Arch; use source mode on this host')
        if problem:issues.append(problem)
        if key in ('control','compositor') and not system.get('runtime') and not (source and module_plan['available']):
            issues.append('Matching Optimux driver/module runtime is missing or requires reboot')
        if key=='modules':issues.extend(module_plan['issues'])
        if not source and key == 'control' and name not in catalog()['components']['control'].get('compositors',['niri']):
            issues.append('Published control bundle does not support '+str(name)+'; use --source')
        if key == 'compositor':
            if source and name:
                try:compositors.recipe(ROOT,name,detected.get('version') if name=='kwin' else None)
                except (OSError,ValueError,RuntimeError) as error:issues.append(str(error))
            elif name not in catalog()['components']:
                issues.append('No published '+str(name)+' component; use --source')
        items[key] = dict(available=not issues,issues=issues)
    needed=set()
    if source:
        for key in chosen:
            component=name if key=='compositor' else key
            if component in ('control','niri','kwin','modules'):needed.update(dependencies.packages(component))
        if 'modules' in chosen:needed.update(p for p in module_plan['packages'] if not p.startswith('nvidia'))
    blockers = [issue for key in sorted(chosen if selected is not None else items) for issue in items[key]['issues']]
    return dict(system=system,compositor=name,source=source,selected=sorted(chosen),components=items,
                blockers=list(dict.fromkeys(blockers)),changes_running_session=False,
                requires_logout='compositor' in chosen or detected.get('session') not in ('wayland',None),full_machine_install_supported=source and module_plan['available'],module_plan=module_plan,
                dependency_packages=sorted(needed),requires_privilege=bool(needed or chosen & {'compositor','modules'}))


def install_selection(selected,prefix,notify,desktop=True,*,source=False,compositor='auto'):
    proposed = plan(selected,source=source,compositor=compositor)
    if proposed['blockers']:
        raise RuntimeError('; '.join(proposed['blockers']))
    if source:
        return install_source(proposed['selected'],prefix,notify,desktop,compositor=proposed['compositor'],proposed=proposed)
    resolved = ['control' if item=='control' else proposed['compositor'] for item in proposed['selected']]
    return install(resolved,prefix,notify,desktop)


@contextmanager
def credential_lease(required):
    if not required or os.geteuid()==0:
        yield;return
    compositors.privilege_command([sys.executable,'--version'])
    stop=threading.Event()
    def keepalive():
        while not stop.wait(45):
            try:subprocess.run(['sudo','-n','-v'],capture_output=True,timeout=10)
            except (OSError,subprocess.SubprocessError):return
    thread=threading.Thread(target=keepalive,daemon=True);thread.start()
    try:yield
    finally:stop.set();thread.join(timeout=1)


def install_source(selected, prefix, notify, desktop=True, *, compositor='auto', proposed=None):
    proposed = proposed or plan(selected,source=True,compositor=compositor)
    if proposed['blockers']:
        raise RuntimeError('; '.join(proposed['blockers']))
    import source
    system, name = proposed['system'],proposed['compositor']
    with operation_lock(prefix) as prefix, credential_lease(proposed['requires_privilege']):
        if 'control' in proposed['selected']:source.require_space(prefix/'cache/source/cargo-target',4)
        if 'compositor' in proposed['selected']:
            _,work,_=compositors.commands(ROOT,prefix/'cache',name,system.get('compositor',{}).get('version') if name=='kwin' else None)
            source.require_space(work/('source/niri/target' if name=='niri' else 'build'),8 if name=='kwin' else 6)
        if 'modules' in proposed['selected']:source.require_space(Path('/usr/src'),3)
        with_compositor = 'compositor' in proposed['selected']
        with_modules = 'modules' in proposed['selected']
        if with_compositor or with_modules or proposed['dependency_packages']:
            compositors.privilege_command([sys.executable,'--version'])
        archive=None
        if with_modules:
            check=[sys.executable,str(ROOT/'components/packaging/dkms/install.py'),'--check-profile',
                '--profile',proposed['module_plan']['profile']]
            source.run(compositors.privilege_command(check),prefix/'firmware-preflight.log',notify)
            archive=modules.linux_archive(prefix/'cache/sources',notify)
        builddeps=['kwin'] if with_compositor and name=='kwin' and host.manager() in ('dnf','apt-get') else []
        if proposed['dependency_packages'] or builddeps:
            command=[sys.executable,str(ROOT/'installer/system.py'),'--packages',*proposed['dependency_packages']]
            if builddeps:command.extend(['--build-dependencies',*builddeps])
            source.run(compositors.privilege_command(command),prefix/'dependency-install.log',notify)
        bundle = source.prepare(ROOT, prefix/'cache/source', notify) if 'control' in proposed['selected'] else None
        runtime = system['runtime']
        staged = None
        if with_compositor:
            staged = compositors.prepare(ROOT,prefix/'cache',name,notify,source.run,
                system.get('compositor',{}).get('version') if name=='kwin' else None)
        if with_modules:
            command=[sys.executable,str(ROOT/'components/packaging/dkms/install.py'),
                '--linux-archive',str(archive),'--kernel',proposed['module_plan']['kernel'],
                '--profile',proposed['module_plan']['profile']]
            source.run(compositors.privilege_command(command),prefix/'dkms-install.log',notify)
            runtime='/opt/optimux/system/runtime'
            record=json.loads(Path('/var/lib/optimux/dkms/install-result.json').read_text())
            if record['kernel']!=proposed['module_plan']['kernel'] or record['nvidia']!=proposed['module_plan']['nvidia']:
                raise RuntimeError('DKMS result does not match the requested stack')
            if not record['modules_installed']:raise RuntimeError('DKMS did not finish installing the module stack')
        if with_compositor:
            installed=compositors.install(ROOT,staged,prefix,runtime,notify,pending=with_modules)
            runtime=installed['runtime']
        if bundle is None:
            completed=['DKMS modules installed; reboot required before switching']
            notify('done',completed[0]);return completed
        target = prefix/'control'
        noctalia_config=Path(os.environ.get('XDG_CONFIG_HOME',Path.home()/'.config'))/'quickshell/noctalia-shell'
        shell = 'noctalia' if name=='niri' and (shutil.which('noctalia-shell') or shutil.which('noctalia') or noctalia_config.is_dir()) else 'none'
        configured = configured_bundle(bundle,prefix/'cache/configured',name,runtime,shell)
        version = json.loads((configured/'manifest.json').read_text())['version']
        action = 'activate' if (target/'releases'/version/'receipt.json').is_file() else 'install'
        command = [sys.executable,str(configured/'installer.py'),action,'--bundle',str(configured),
                   '--prefix',str(target),'--runtime',str(runtime),'--shell',shell,'--backend',name]
        if action=='activate':command.extend(['--version',version])
        result = subprocess.run(command,capture_output=True,text=True)
        if result.returncode:raise RuntimeError(result.stderr.strip() or 'Source installation failed')
        if with_compositor and name=='niri':
            compositors.register_niri(ROOT,target)
            config = Path(os.environ.get('XDG_CONFIG_HOME',Path.home()/'.config'))/'optimux/session.json'
            config.parent.mkdir(parents=True,exist_ok=True)
            temporary=config.with_suffix('.new');temporary.write_text(json.dumps({'control':str(target)})+'\n');temporary.chmod(0o600);temporary.replace(config)
        if desktop:install_desktop(target)
        completed = ['Installed '+version+' for '+name]
        if with_compositor:completed.append('Log out and select '+('Niri (Optimux)' if name=='niri' else 'Plasma (Optimux Test)')+' at the login screen')
        if with_modules:completed.append('Reboot required to load matching DKMS modules; switching stays disabled until then')
        notify('done','; '.join(completed))
        return completed


def configured_bundle(bundle, cache, compositor, runtime, shell):
    # A source build can have distinct immutable installations for each desktop/runtime.
    settings=json.dumps([compositor,str(runtime),shell,platform.freedesktop_os_release().get('ID','unknown')])
    identity=hashlib.sha256(settings.encode()).hexdigest()[:10]
    data=json.loads((bundle/'manifest.json').read_text())
    data['version'] += '-'+identity
    data['default_backend']=compositor
    data['distributions']=[platform.freedesktop_os_release().get('ID','unknown')]
    target=cache/data['version'];cache.mkdir(parents=True,exist_ok=True)
    if target.exists():
        if json.loads((target/'manifest.json').read_text()) != data:raise ValueError('Configured source bundle changed')
        return target
    with tempfile.TemporaryDirectory(prefix='.configure-',dir=cache) as tmp:
        stage=Path(tmp)/'bundle';shutil.copytree(bundle,stage)
        (stage/'manifest.json').write_text(json.dumps(data,indent=2)+'\n')
        files=sorted(p for p in stage.rglob('*') if p.is_file() and p.name!='SHA256SUMS')
        (stage/'SHA256SUMS').write_text(''.join(sha(p)+'  '+str(p.relative_to(stage))+'\n' for p in files))
        stage.rename(target)
    return target


def install_desktop(target):
    data = Path(os.environ.get('XDG_DATA_HOME', Path.home()/'.local/share'))
    applications = data/'applications'
    applications.mkdir(parents=True, exist_ok=True)
    launcher = target/'current/bin/optimux'
    icon = target/'current/share/icons/optimux.png'
    (applications/'dev.optimus.Control.desktop').write_text(
        '[Desktop Entry]\nType=Application\nName=Optimux\nComment=Choose the display GPU\nExec='+
        json.dumps(str(launcher))+' gui\nIcon='+str(icon)+
        '\nTerminal=false\nCategories=Settings;HardwareSettings;\nStartupWMClass=dev.optimus.Control\n')
