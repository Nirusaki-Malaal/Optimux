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

ROOT=Path(__file__).resolve().parents[1]
REPOSITORY='Nirusaki-Malaal/Optimux'


def sha(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def inspect():
    try:distro=platform.freedesktop_os_release().get('ID','unknown')
    except OSError:distro='unknown'
    runtime=None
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
        except (OSError,KeyError,ValueError,subprocess.SubprocessError):continue
    supported=distro=='arch' and platform.machine()=='x86_64'
    return dict(distribution=distro,architecture=platform.machine(),kernel=platform.release(),
                runtime=str(runtime) if runtime else None,supported=supported,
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
    if not system['supported']:raise RuntimeError('This binary release requires Arch Linux x86-64')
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
    if not system['supported']:raise RuntimeError('This binary release requires Arch Linux x86-64')
    if 'control' in selected and not system['runtime']:raise RuntimeError('Control requires an existing compatible Optimux runtime')
    with operation_lock(prefix) as prefix:return _install(selected,prefix,notify,desktop)


def rollback(prefix):
    with operation_lock(prefix) as prefix:
        command=['python3',str(ROOT/'components/packaging/installer.py'),'rollback','--prefix',str(prefix/'control')]
        result=subprocess.run(command,capture_output=True,text=True,timeout=60)
        if result.returncode:raise RuntimeError(result.stderr.strip() or 'No verified previous release is available')
        return 'Previous control release selected. Running session unchanged.'


def install_source(selected, prefix, notify, desktop=True):
    if set(selected) != {'control'}:
        raise ValueError('--source installs control userspace only; compositor/module builds are separate components')
    system = inspect()
    if not system['supported']:
        raise RuntimeError('Source installation currently supports Arch Linux x86-64')
    if not system['runtime']:
        raise RuntimeError('Source control requires an existing compatible Optimux runtime')
    import source
    with operation_lock(prefix) as prefix:
        bundle = source.prepare(ROOT, prefix/'cache/source', notify)
        target = prefix/'control'
        version = json.loads((bundle/'manifest.json').read_text())['version']
        action = 'activate' if (target/'releases'/version/'receipt.json').is_file() else 'install'
        command = [sys.executable, str(bundle/'installer.py'), action, '--bundle', str(bundle),
                   '--prefix', str(target), '--runtime', system['runtime'], '--shell', 'noctalia']
        if action == 'activate':
            command.extend(['--version', version])
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or 'Source installation failed')
        if desktop:
            install_desktop(target)
        notify('done', 'Installed checkout userspace; running session unchanged')
        return ['Installed source '+json.loads((bundle/'manifest.json').read_text())['version']]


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
