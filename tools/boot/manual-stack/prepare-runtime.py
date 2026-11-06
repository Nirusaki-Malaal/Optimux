#!/usr/bin/env python3
"""Stage the matching NVIDIA runtime and versioned test compositor.

Also installs the signed package's missing, version-specific firmware directory.
Existing firmware versions and system graphics libraries are never replaced.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

BASE = Path(__file__).resolve().parent
RESEARCH = BASE.parent.parent

def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def main():
    package = json.loads((BASE / 'userspace-package.json').read_text())
    archive = Path(package['package'])
    if not package['signature_verified'] or sha(archive) != package['sha256']:
        raise RuntimeError('Userspace package is incomplete or changed')
    subprocess.run(['pacman-key', '--verify', str(archive) + '.sig'], check=True)
    runtime = BASE / 'runtime'
    if runtime.exists():
        raise RuntimeError('Runtime already exists; inspect before replacing')
    root = runtime / 'package-root'
    root.mkdir(parents=True)
    subprocess.run(['bsdtar', '-xf', str(archive), '-C', str(root),
        'usr/lib', 'usr/share/glvnd', 'usr/share/vulkan', 'usr/bin/nvidia-smi'], check=True)
    firmware = root / 'usr/lib/firmware/nvidia/620.70.06'
    target = Path('/usr/lib/firmware/nvidia/620.70.06')
    if target.exists():
        for file in firmware.iterdir():
            if not (target / file.name).is_file() or sha(file) != sha(target / file.name):
                raise RuntimeError('Existing pinned firmware differs: ' + file.name)
    else:
        if os.geteuid() != 0:
            raise RuntimeError('Adding the versioned firmware requires root')
        shutil.copytree(firmware, target)
    # Stripping debug information does not optimize a development build.
    # Only deploy the release artifact to performance-sensitive manual sessions.
    binary = RESEARCH / 'niri-release-cache/release/niri'
    destination = runtime / 'bin/niri'
    destination.parent.mkdir()
    subprocess.run(['strip', '--strip-debug', '-o', str(destination), str(binary)], check=True)
    destination.chmod(0o755)
    (runtime / 'gbm').mkdir()
    (runtime / 'gbm/nvidia-drm_gbm.so').symlink_to('../package-root/usr/lib/libnvidia-allocator.so.620.70.06')
    (runtime / 'gbm/dri_gbm.so').symlink_to('/usr/lib/gbm/dri_gbm.so')
    report = {'kernel': '7.3.4-optimus-manual', 'nvidia_version': '620.70.06',
        'package_sha256': package['sha256'], 'niri_sha256': sha(destination),
        'firmware': {file.name: sha(file) for file in firmware.iterdir()},
        'system_graphics_libraries_replaced': False, 'runtime': str(runtime)}
    (runtime / 'manifest.json').write_text(json.dumps(report, indent=2) + '\n')
    print('Staged versioned compositor and matching NVIDIA userspace; added only missing 620.70.06 firmware.')

if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error))
