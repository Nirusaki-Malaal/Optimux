#!/usr/bin/python3
"""Build only Optimux's external registry, coordinator and Intel modules."""
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys


def build(kernel,sdk_root=Path('/var/lib/optimux/dkms/sdk')):
    if not re.fullmatch(r'7\.3\.6-[A-Za-z0-9_.+-]+', kernel):
        raise ValueError('No reviewed Intel source recipe for ' + kernel)
    root = Path.cwd()
    headers = Path('/usr/lib/modules') / kernel / 'build'
    jobs = str(min(os.cpu_count() or 1, 4))
    symbols = root / 'registry/Module.symvers'
    for relative in ('registry', 'core', 'linux/drivers/gpu/drm/i915'):
        command = ['make', '-C', str(headers), 'M=' + str(root / relative), '-j' + jobs]
        if relative != 'registry':
            command.append('KBUILD_EXTRA_SYMBOLS=' + str(symbols))
        subprocess.run(command + ['modules'], check=True)
    sdk = sdk_root / kernel
    sdk.mkdir(parents=True, exist_ok=True)
    for name in ('registry/Module.symvers', 'core/stock-compat.h'):
        source = root / name
        temporary = sdk / (source.name + '.new')
        shutil.copy2(source, temporary)
        temporary.replace(sdk / source.name)


if __name__ == '__main__':
    build(sys.argv[1])
