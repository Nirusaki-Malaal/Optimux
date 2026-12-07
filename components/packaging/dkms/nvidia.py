#!/usr/bin/python3
"""Extend the distribution NVIDIA DKMS build without changing its source package."""
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import tempfile

SOURCE = Path('/usr/src/optimux-current')
STATE = Path('/var/lib/optimux/dkms')

def publish(candidate, target):
    backup = Path(tempfile.mkdtemp(prefix='.optimux-original-', dir=target.parent))
    moved = []
    try:
        for name in ('kernel-open', 'src'):
            (target / name).rename(backup / name)
            moved.append(name)
            (candidate / name).rename(target / name)
        marker = target / 'optimux-stock-port.json'
        temporary = marker.with_suffix('.new')
        shutil.copy2(candidate / marker.name, temporary)
        temporary.replace(marker)
    except BaseException:
        for name in reversed(moved):
            if (target / name).exists():
                shutil.rmtree(target / name)
            (backup / name).rename(target / name)
        (target / 'optimux-stock-port.json').unlink(missing_ok=True)
        raise
    finally:
        shutil.rmtree(backup)


def record(kernel, state, reason):
    STATE.mkdir(parents=True, exist_ok=True)
    path = STATE / (kernel + '.json')
    temporary = path.with_suffix('.new')
    temporary.write_text(json.dumps(dict(kernel=kernel, state=state, reason=reason), indent=2) + '\n')
    temporary.replace(path)
    print('Optimux DKMS: ' + reason, flush=True)


def prepare(kernel):
    target = Path.cwd()
    if (target / 'optimux-stock-port.json').is_file():
        return
    try:
        recipe = json.loads((SOURCE / 'recipe.json').read_text())
        version = re.search(r'^NVIDIA_VERSION\s*=\s*(\S+)', (target / 'version.mk').read_text(), re.M).group(1)
        if kernel.split('-')[0] != recipe['kernel'] or version not in recipe['nvidia']:
            record(kernel, 'stock', 'No reviewed Optimux recipe; building the distribution NVIDIA module unchanged.')
            return
        # This is a different DKMS package; no NVIDIA build directory is re-entered.
        subprocess.run(['dkms', 'install', 'optimux/'+recipe.get('package_version','0.1.0'), '-k', kernel], check=True)
        sdk = STATE / 'sdk' / kernel
        if not (sdk / 'Module.symvers').is_file():
            raise RuntimeError('Matching registry symbols are missing')
        with tempfile.TemporaryDirectory(prefix='.optimux-nvidia-', dir=target.parent) as temporary:
            candidate = Path(temporary) / 'source'
            shutil.copytree(target, candidate, symlinks=True)
            patches = SOURCE / 'components/drivers/nvidia/patches'
            for name, digest in recipe['patches'].items():
                patch = patches / name
                if hashlib.sha256(patch.read_bytes()).hexdigest() != digest:
                    raise ValueError('NVIDIA patch checksum differs: ' + name)
                subprocess.run(['git', 'apply', '--check', str(patch)], cwd=candidate, check=True)
                subprocess.run(['git', 'apply', str(patch)], cwd=candidate, check=True)
            script = SOURCE / 'components/kernel/handoff/stock-kernel/prepare-nvidia.py'
            runpy.run_path(str(script))['prepare'](candidate, sdk)
            # The build directory is private to DKMS. Publish only a fully prepared tree.
            publish(candidate, target)
        record(kernel, 'prepared', 'Optimux NVIDIA source prepared for ' + version)
    except Exception as error:
        # Preparation happens on a copy, so a rejected recipe still permits a stock build.
        record(kernel, 'stock', 'Optimux preparation failed; keeping stock NVIDIA: ' + str(error))


def build(kernel):
    command = ['make', '-j' + str(min(os.cpu_count() or 1, 4)), 'IGNORE_PREEMPT_RT_PRESENCE=1',
               "NV_EXCLUDE_BUILD_MODULES=", 'KERNEL_UNAME=' + kernel]
    if Path('optimux-stock-port.json').is_file():
        command.append('KBUILD_EXTRA_SYMBOLS=' + str(STATE / 'sdk' / kernel / 'Module.symvers'))
    subprocess.run(command + ['modules'], check=True)


if __name__ == '__main__':
    action, kernel = sys.argv[1:3]
    if not re.fullmatch(r'[A-Za-z0-9_.+-]+', kernel):
        raise ValueError('Invalid kernel release')
    {'prepare': prepare, 'build': build}[action](kernel)
