"""Download verified userspace components and keep the running session intact."""
import hashlib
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
    choices=sorted(Path('/opt/optimux').glob('stock-*/runtime/manifest.json'),reverse=True)
    choices.append(Path('/opt/optimus-manual/manifest.json'))
    for file in choices:
        try:
            record=json.loads(file.read_text())
            if record['kernel']==platform.release() and (file.parent/'session').is_file():
                runtime=file.parent;break
        except (OSError,KeyError,ValueError):continue
    supported=distro=='arch' and platform.machine()=='x86_64'
    return dict(distribution=distro,architecture=platform.machine(),kernel=platform.release(),
                runtime=str(runtime) if runtime else None,supported=supported,
                github_cli_available=bool(shutil.which('gh')),
                kernel_rebuild=False,automatic_switching_enabled=False)


def catalog():
    return json.loads((ROOT/'installer/catalog.json').read_text())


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
            ['gh', 'auth', 'status'], capture_output=True).returncode == 0
        if authenticated:
            result = subprocess.run(
                ['gh', 'release', 'download', catalog()['tag'], '--repo', REPOSITORY,
                 '--pattern', asset, '--dir', directory], capture_output=True, text=True)
            if result.returncode:
                raise RuntimeError(result.stderr.strip() or 'GitHub download failed')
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
            with urllib.request.urlopen(request, timeout=60) as response, temporary.open('wb') as output:
                shutil.copyfileobj(response, output)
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


def install(selected,prefix,notify,desktop=True):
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
        folder=cache/('control-bundle-'+catalog()['control_version'])
        if not folder.exists():bundle=extract_bundle(archive,folder)
        else:
            matches=list(folder.glob('*/manifest.json'))
            if len(matches)!=1:raise ValueError('Invalid cached control bundle')
            bundle=matches[0].parent
        target=prefix/'control'
        version=catalog()['control_version']
        receipt=target/'releases'/version/'receipt.json'
        action='activate' if receipt.exists() else 'install'
        notify('install','Installing GUI and policy')
        command=['python3',str(bundle/'installer.py'),action,'--bundle',str(bundle),
                 '--prefix',str(target),'--runtime',system['runtime'],'--shell','noctalia']
        if action=='activate':command.extend(['--version',version])
        result=subprocess.run(command,capture_output=True,text=True)
        if result.returncode:raise RuntimeError(result.stderr.strip() or 'Control installation failed')
        if desktop:
            data=Path(os.environ.get('XDG_DATA_HOME',Path.home()/'.local/share'))
            applications=data/'applications';applications.mkdir(parents=True,exist_ok=True)
            launcher=target/'current/bin/optimus-control'
            icon=target/'current/share/icons/optimux.png'
            text='[Desktop Entry]\nType=Application\nName=Optimux\nComment=Choose the display GPU\nExec='+json.dumps(str(launcher))+'\nIcon='+str(icon)+'\nTerminal=false\nCategories=Settings;HardwareSettings;\nStartupWMClass=dev.optimus.Control\n'
            (applications/'dev.optimus.Control.desktop').write_text(text)
        completed.append('GUI and policy installed; Auto remains unchanged')
    notify('done','Installation complete')
    return completed


def rollback(prefix):
    command=['python3',str(ROOT/'components/packaging/installer.py'),'rollback','--prefix',str(prefix/'control')]
    result=subprocess.run(command,capture_output=True,text=True)
    if result.returncode:raise RuntimeError(result.stderr.strip() or 'No verified previous release is available')
    return 'Previous control release selected. Running session unchanged.'
