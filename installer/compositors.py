"""Compositor selection and isolated build recipes used by every installer UI."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

NAMES = ('niri', 'kwin')


def detect(env=None, query=subprocess.run):
    env = os.environ if env is None else env
    import runpy
    helper = Path(__file__).resolve().parents[1]/'components/policy/session_backend.py'
    name = runpy.run_path(str(helper))['detect_backend'](env)
    session = env.get('XDG_SESSION_TYPE','unknown').lower()
    version = None
    if name == 'kwin':
        try:
            result = query(['pacman', '-Q', 'kwin'], capture_output=True, text=True, timeout=5)
            match = re.fullmatch(r'kwin\s+(?:\d+:)?(\d+\.\d+\.\d+)(?:-\S+)?\s*', result.stdout)
            if result.returncode == 0 and match:
                version = match[1]
        except (OSError, subprocess.SubprocessError):
            pass
        if version is None:
            for command in (['kwin_wayland','--version'],['rpm','-q','--qf','%{VERSION}','kwin-wayland'],['dpkg-query','-W','-f=${Version}','kwin-wayland']):
                try:
                    result=query(command,capture_output=True,text=True,timeout=5)
                    match=re.search(r'(?<![0-9.])(\d+\.\d+\.\d+)(?![0-9.])',result.stdout)
                    if result.returncode==0 and match:version=match[1];break
                except (OSError,subprocess.SubprocessError):pass
    return dict(id=name, session=session, version=version,
                reason=None if name else 'Cannot identify one active compositor. Select --compositor niri or --compositor kwin.')


def resolve(requested, detected):
    if requested != 'auto':
        if requested not in NAMES:
            raise ValueError('Unsupported compositor: '+requested)
        return requested
    if not detected.get('id'):
        raise ValueError(detected.get('reason') or 'Select a compositor explicitly')
    return detected['id']


def recipe(root, name, version=None):
    path = root/'components/compositors'/name/'recipe/manifest.json'
    if not path.is_file():
        raise RuntimeError('Compositor source installation requires the complete checkout (--source)')
    data = json.loads(path.read_text())
    result = dict(id=data['id'], name=name)
    if name == 'kwin':
        base = data['sources']['kwin']
        choices = [base, *base.get('compatible_bases', [])]
        selected = next((item for item in choices if item['tag'] == 'v'+version), None) if version else base
        if selected is None:
            raise ValueError('KWin '+str(version)+' has no reviewed recipe. Supported: '+', '.join(x['tag'][1:] for x in choices))
        result.update(tag=selected['tag'], repository=base['repository'], base_commit=selected['base_commit'])
    return result


def commands(root, cache, name, version=None):
    record = recipe(root, name, version)
    component = root/'components/compositors'/name
    import hashlib
    recipe_hash = hashlib.sha256((component/'recipe/manifest.json').read_bytes()).hexdigest()[:12]
    variant = record['id']+'-'+recipe_hash+(('-'+record['base_commit'][:12]) if name=='kwin' else '')
    work = cache/name/variant
    if name == 'niri':
        return record, work, [
            [sys.executable, str(component/'build.py'), 'prepare', '--work', str(work/'source')],
            [sys.executable, str(component/'build.py'), 'build', '--skip-tests', '--work', str(work/'source'), '--output', str(work/'dist')]]
    upstream, patched, build, staged = (work/key for key in ('upstream', 'patched', 'build', 'staged'))
    return record, work, [
        ['git', 'clone', '--no-checkout', record['repository'], str(upstream)],
        [sys.executable, str(component/'prepare.py'), '--source', str(upstream), '--output', str(patched), '--tag', record['tag']],
        ['cmake', '-S', str(patched), '-B', str(build), '-G', 'Ninja', '-DCMAKE_BUILD_TYPE=Release',
         '-DCMAKE_INSTALL_PREFIX=/usr', '-DCMAKE_INSTALL_LIBDIR=lib', '-DBUILD_TESTING=OFF',
         '-DKWIN_BUILD_OPTIMUX_HANDOFF=ON', '-DOPTIMUX_HANDOFF_CLIENT_SOURCE_DIR='+str(root/'components/handoff-client')],
        ['cmake', '--build', str(build), '--parallel', str(min(os.cpu_count() or 1, 4))],
        ['cmake', '--install', str(build), '--prefix', '/usr']]


def prepare(root, cache, name, notify, run, version=None):
    record, work, steps = commands(root, cache, name, version)
    work.mkdir(parents=True, exist_ok=True)
    log = work/'build.log'
    if name == 'niri':
        # prepare.py validates the source receipt; never trust a half-prepared tree.
        if not (work/'source/prepared.json').is_file():
            if (work/'source').exists():
                shutil.rmtree(work/'source')
            run(steps[0], log, notify)
        run(steps[1], log, notify)
        archive = work/'dist'/(record['id']+'.tar.gz')
        if not archive.is_file():
            raise RuntimeError('Niri build did not produce its declared archive')
        return dict(name=name, path=archive, recipe=record)
    upstream, patched = work/'upstream', work/'patched'
    if not upstream.exists():
        run(steps[0], log, notify)
    if not patched.exists():
        run(steps[1], log, notify)
    # Reuse the existing component's commit/tree/patch verification before compiling.
    import runpy
    runpy.run_path(str(root/'components/compositors/kwin/build.py'))['verify_source'](patched)
    for step in steps[2:-1]:
        run(step, log, notify)
    staged = work/'staged'
    environment = dict(os.environ, DESTDIR=str(staged))
    run(steps[-1], log, notify, env=environment)
    return dict(name=name, path=staged/'usr', recipe=record)


def privilege_command(command):
    if os.geteuid() == 0:
        return command
    if not shutil.which('sudo') or subprocess.run(['sudo', '-n', 'true'], capture_output=True).returncode:
        raise RuntimeError('Compositor session registration needs root. Run sudo -v in this terminal, then retry. Completed builds stay cached.')
    return ['sudo', '-n', *command]


def runtime_view(base, binary, prefix, pending=False):
    """Keep the verified driver stack while pinning the newly installed niri."""
    import hashlib
    import tempfile
    base, binary = Path(base).resolve(), Path(binary).resolve()
    launcher = base/'session'
    if launcher.stat().st_uid != 0 or launcher.stat().st_mode & 0o022:
        raise ValueError('Base runtime verifier is not root-managed')
    if not pending:
        subprocess.run([sys.executable, '-c', "import runpy,sys;runpy.run_path(sys.argv[1])['verify']()",
                        str(launcher)], check=True, capture_output=True, timeout=10)
    else:
        data=json.loads((base/'manifest.json').read_text())
        for record in data['kernel_modules'].values():
            path=Path(record['path']).resolve(strict=True)
            if not path.is_relative_to(Path('/usr/lib/modules')/data['kernel']):
                raise ValueError('Staged module is outside the target kernel tree')
            with path.open('rb') as stream:
                if hashlib.file_digest(stream,'sha256').hexdigest()!=record['sha256']:
                    raise ValueError('Staged module changed before compositor installation')
    def digest(path):
        with path.open('rb') as stream:
            return hashlib.file_digest(stream, 'sha256').hexdigest()
    data = json.loads((base/'manifest.json').read_text())
    data['niri_sha256'] = digest(binary)
    data['hardware_switch_verified'] = False
    data['physical_handoffs'] = []
    data['base_runtime'] = str(base)
    identity = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:16]
    views = prefix/'runtimes'; views.mkdir(parents=True, exist_ok=True)
    target = views/identity
    if target.exists():
        if json.loads((target/'manifest.json').read_text()) != data or digest(target/'bin/niri') != data['niri_sha256']:
            raise ValueError('Existing compositor runtime changed')
        return target
    with tempfile.TemporaryDirectory(prefix='.runtime-', dir=views) as tmp:
        stage = Path(tmp)/'runtime'; stage.mkdir()
        for path in base.iterdir():
            if path.name not in ('manifest.json', 'bin', 'session'):
                (stage/path.name).symlink_to(path, target_is_directory=path.is_dir())
        (stage/'bin').mkdir()
        for path in (base/'bin').iterdir():
            if path.name != 'niri':
                (stage/'bin'/path.name).symlink_to(path)
        shutil.copy2(binary, stage/'bin/niri')
        shutil.copy2(launcher, stage/'session')
        (stage/'manifest.json').write_text(json.dumps(data, indent=2)+'\n')
        stage.chmod(0o755)
        stage.rename(target)
    return target


def install(root, prepared, prefix, runtime, notify, pending=False):
    import hashlib
    import runpy
    name, path = prepared['name'], prepared['path']
    if name == 'niri':
        api = runpy.run_path(str(root/'components/compositors/niri/install.py'))
        result = api['install'](path, prefix/'compositors/niri', None, True)
        view = runtime_view(runtime, Path(result['binary']), prefix,pending=pending)
        return dict(compositor=name, runtime=str(view), binary=result['binary'], session_required=True)
    binary = path/'bin/kwin_wayland'
    if not binary.is_file():
        raise RuntimeError('Staged KWin is missing its executable')
    identity = hashlib.sha256(binary.read_bytes()).hexdigest()[:12]
    target = Path('/opt/optimux/compositors/kwin')/(prepared['recipe']['id']+'-'+identity)
    command = [sys.executable, str(root/'components/compositors/kwin/install.py'), '--staged', str(path), '--prefix', str(target)]
    notify('install', 'Registering an additional Optimux Plasma session')
    result = subprocess.run(privilege_command(command), capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or 'KWin installation failed; build remains cached')
    return dict(compositor=name, runtime=str(runtime), binary=str(target/'bin/kwin_wayland'), session_required=True)


def register_niri(root, control):
    command = [sys.executable, str(Path(__file__).resolve()), '--register-niri', '--control', str(control)]
    result = subprocess.run(privilege_command(command), capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or 'Niri session registration failed')


def register_niri_system(root, sysroot=Path('/')):
    if os.geteuid() != 0:
        raise RuntimeError('System session registration needs root')
    source = root/'components/packaging/user_session.py'
    target = sysroot/'usr/lib/optimux/user-session'
    entry = sysroot/'usr/local/share/wayland-sessions/niri-optimux.desktop'
    if entry.exists() and 'X-Optimux-Managed=true' not in entry.read_text():
        raise ValueError('An unrelated niri session entry already exists')
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target); target.chmod(0o755)
    entry.parent.mkdir(parents=True, exist_ok=True)
    text = '[Desktop Entry]\nType=Application\nName=Niri (Optimux)\nDesktopNames=niri\nExec=/usr/lib/optimux/user-session\nTryExec=/usr/lib/optimux/user-session\nX-Optimux-Managed=true\n'
    temporary = entry.with_suffix('.new'); temporary.write_text(text); temporary.chmod(0o644); temporary.replace(entry)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--register-niri', action='store_true', required=True)
    parser.add_argument('--control', type=Path, required=True)
    args = parser.parse_args()
    register_niri_system(Path(__file__).resolve().parents[1])
