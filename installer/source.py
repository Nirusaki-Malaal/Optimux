"""Build the checked-out userspace components, without downloading release assets."""
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def snapshot(root):
    result = hashlib.sha256()
    for folder in ('components', 'tools', 'assets', 'docs'):
        for path in sorted((root/folder).rglob('*')):
            if not path.is_file() or '__pycache__' in path.parts or path.suffix == '.pyc':
                continue
            result.update(str(path.relative_to(root)).encode()+b'\0')
            result.update(bytes.fromhex(digest(path)))
    return result.hexdigest()


def revision(root):
    archive = root/'.optimux-source.json'
    if archive.is_file():
        value = json.loads(archive.read_text())['revision']
    else:
        value = subprocess.check_output(['git', '-C', str(root), 'rev-parse', 'HEAD'], text=True).strip()
    if len(value) != 40 or any(c not in '0123456789abcdef' for c in value):
        raise ValueError('Cannot identify the source revision')
    return value


def require_space(path, gib):
    path=Path(path).expanduser()
    existing=path
    while not existing.exists():existing=existing.parent
    free=shutil.disk_usage(existing).free/(1024**3)
    if free<gib:
        raise RuntimeError(f'Not enough disk space for {path}: {free:.1f} GiB free; '
                           f'at least {gib} GiB required. Free space or move the build cache to a larger filesystem before retrying.')


def run(command, log, notify, *, env=None):
    notify('build', 'Running '+Path(str(command[0])).name+'; log: '+str(log))
    environment=dict(os.environ if env is None else env, PYTHONUNBUFFERED='1', CARGO_TERM_COLOR='never')
    with log.open('a') as output, subprocess.Popen(command, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, errors='replace', bufsize=1, env=environment) as process:
        for line in process.stdout:
            output.write(line);output.flush()
            notify('log',line.rstrip('\r\n'))
        code=process.wait()
    if code:
        tail = '\n'.join(log.read_text(errors='replace').splitlines()[-15:])
        raise RuntimeError('Source build failed. '+str(log)+'\n'+tail)


def prepare(root, cache, notify, *, gui=None, x11=None, nvml=None, profile=None):
    root = Path(root).resolve()
    if not (root/'components/control-ui/Cargo.lock').is_file():
        raise RuntimeError('--source requires a complete Optimux checkout')
    if gui is None and x11 is None and nvml is None:
        import dependencies
        issues = dependencies.missing('control')
        if issues:
            raise RuntimeError('; '.join(issues))
    commit = revision(root)
    initial = snapshot(root)
    cache.mkdir(parents=True, exist_ok=True)
    log = cache/'source-build.log'
    if gui is None:
        if not shutil.which('cargo'):
            raise RuntimeError('Source builds require Rust/cargo, a C compiler and GPUI development libraries. See installer/README.md.')
        target = cache/'cargo-target'
        run(['cargo', 'build', '--locked', '--release', '--jobs', str(min(os.cpu_count() or 1, 4)), '--manifest-path',
             str(root/'components/control-ui/Cargo.toml'), '--target-dir', str(target)], log, notify)
        gui = target/'release/optimus-control'
    if x11 is None:
        if not shutil.which('pkg-config') or not shutil.which('cc'):
            raise RuntimeError('Install a C compiler, pkg-config, libX11 and libXres development files')
        flags = subprocess.run(['pkg-config', '--cflags', '--libs', 'x11', 'xres'], capture_output=True, text=True)
        if flags.returncode:
            raise RuntimeError('X11 provenance helper requires libX11 and libXres development files: '+flags.stderr.strip())
        x11 = cache/'x11-probe'
        run(['cc', '-O2', str(root/'components/policy/x11_probe.c'), '-o', str(x11),
             *shlex.split(flags.stdout)], log, notify)
    if nvml is None:
        environment = cache/'python'
        if not (environment/'bin/python').is_file():
            run([sys.executable, '-m', 'venv', str(environment)], log, notify)
        nvml = cache/'nvml'
        run([str(environment/'bin/python'), '-m', 'pip', 'install', '--disable-pip-version-check',
             '--no-deps', '--upgrade', '--target', str(nvml), '-r',
             str(root/'components/policy/requirements-nvml.txt')], log, notify)
    gui, x11, nvml = Path(gui).resolve(), Path(x11).resolve(), Path(nvml).resolve()
    inputs = hashlib.sha256((initial+digest(gui)+digest(x11)+digest(nvml/'pynvml.py')).encode()).hexdigest()
    version = '0.1.0-git.'+commit[:12]+'.'+inputs[:12]
    bundle = cache/version
    if not bundle.exists():
        with tempfile.TemporaryDirectory(prefix='.source-bundle-', dir=cache) as tmp:
            staged = Path(tmp)/'bundle'
            command = [sys.executable, str(root/'components/packaging/build.py'), '--output', str(staged),
                       '--version', version, '--gui', str(gui), '--x11', str(x11), '--nvml', str(nvml)]
            if profile:
                command.extend(['--platform-profile', str(profile)])
            run(command, log, notify)
            if snapshot(root) != initial:
                raise RuntimeError('Checkout changed during the build. Retry from a stable checkout.')
            (staged/'source.json').write_text(json.dumps(dict(revision=commit, tree_sha256=initial,
                inputs_sha256=inputs, built_from_checkout=True), indent=2)+'\n')
            staged.rename(bundle)
    notify('verify', 'Built source revision '+commit[:12]+' as '+version)
    return bundle
