#!/usr/bin/env python3
"""Verify and install the staged Rust kernel; keep the live desktop running."""
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile

BASE = Path(__file__).resolve().parent
HELPERS = runpy.run_path(str(BASE / 'build-predator-support.py'))
OUT, RELEASE, sha = HELPERS['OUT'], HELPERS['RELEASE'], HELPERS['sha']
RUNTIME = Path('/opt/optimus-manual')


def write(path, value):
    path.write_text(json.dumps(value, indent=2) + '\n')


def replace(source, destination):
    temp = destination.with_name(destination.name + '.predator-new')
    shutil.copy2(source, temp)
    temp.replace(destination)
    if sha(source) != sha(destination):
        raise RuntimeError('Installed hash mismatch: ' + str(destination))


def main():
    if os.geteuid() != 0:
        raise RuntimeError('Root is required')
    stage = json.loads((OUT / 'stage.json').read_text())
    if stage['installed']:
        raise RuntimeError('Revision already installed')
    root = Path(stage['module_root'])
    modules = root / 'lib/modules' / RELEASE
    kernel = OUT / ('vmlinuz-' + RELEASE)
    if sha(kernel) != stage['kernel_sha256'] or sha(OUT / 'config') != stage['config_sha256']:
        raise RuntimeError('Kernel artifact changed')
    for entry in stage['modules'].values():
        if sha(entry['path']) != entry['sha256']:
            raise RuntimeError('Staged module changed: ' + entry['path'])
    for row in (modules / 'modules.dep').read_text().splitlines():
        for name in row.replace(':', ' ').split():
            if not (modules / name).is_file():
                raise RuntimeError('Missing dependency: ' + name)
    config = OUT / 'mkinitcpio.conf'
    config.write_text((BASE / 'mkinitcpio.conf').read_text() + '\nMODULES+=(predatrix_sense)\n')
    image = OUT / ('initramfs-' + RELEASE + '.img')
    with (BASE.parent.parent / 'validation/predator-initramfs.log').open('w') as log:
        subprocess.run(['mkinitcpio', '--nopost', '-k', RELEASE, '-r', str(root), '-c', str(config),
                        '-g', str(image)], stdout=log, stderr=subprocess.STDOUT, check=True)
    runtime = json.loads((RUNTIME / 'manifest.json').read_text())
    with tempfile.TemporaryDirectory(prefix='predator-image-') as directory:
        tree = Path(directory)
        subprocess.run(['lsinitcpio', '--extract', str(image)], cwd=tree,
                        stdout=subprocess.DEVNULL, check=True)
        for name, entry in stage['modules'].items():
            found = list(tree.rglob(name + '.ko'))
            if len(found) != 1 or sha(found[0]) != entry['sha256']:
                raise RuntimeError('Initramfs module mismatch: ' + name)
        for name in ('i915', 'vfat', 'ntfs3'):
            if len(list(tree.rglob(name + '.ko*'))) != 1:
                raise RuntimeError('Missing boot prerequisite: ' + name)
        for name, digest in runtime['firmware'].items():
            if sha(tree / 'usr/lib/firmware/nvidia/620.70.06' / name) != digest:
                raise RuntimeError('Pinned firmware changed: ' + name)
    stack = json.loads((BASE / 'stack-manifest.json').read_text())
    stack.update(kernel_sha256=stage['kernel_sha256'], config_sha256=stage['config_sha256'],
                 module_root=str(root), candidate_revision='predator-rust')
    stack['modules'] = {name: entry for name, entry in stage['modules'].items() if name != 'predatrix_sense'}
    stack['predator_sense'] = stage['modules']['predatrix_sense']
    boot = json.loads((BASE / 'boot-verification.json').read_text())
    boot.update(kernel_sha256=stage['kernel_sha256'], config_sha256=stage['config_sha256'],
                initramfs_sha256=sha(image), module_root=str(root), image=str(image), predator_module_present=True)
    i915 = list(modules.rglob('i915.ko*'))
    if len(i915) != 1:
        raise RuntimeError('Ambiguous i915 module')
    module_id = runpy.run_path(str(BASE / 'install-test.py'))['module_id']
    runtime['kernel_modules']['i915']['elf_build_id'] = module_id(i915[0])
    runtime['predator_sense_rust_kernel'] = True
    destination = Path('/usr/lib/modules') / RELEASE
    prepared = destination.with_name(RELEASE + '.predator-new')
    module_backup = destination.with_name(RELEASE + '.pre-predator-rust')
    backup = OUT / 'rollback'
    if prepared.exists() or backup.exists() or module_backup.exists():
        raise RuntimeError('Installation backup already exists')
    shutil.copytree(modules, prepared, symlinks=True)
    backup.mkdir()
    updates = {
        BASE / ('vmlinuz-' + RELEASE): kernel,
        Path('/boot/optimus-manual') / kernel.name: kernel,
        BASE / image.name: image,
        Path('/boot/optimus-manual') / image.name: image,
    }
    write(OUT / 'stack-manifest.json', stack)
    write(OUT / 'boot-verification.json', boot)
    write(OUT / 'runtime-manifest.json', runtime)
    for path in (BASE / 'stack-manifest.json', BASE / 'runtime/stack-manifest.json', RUNTIME / 'stack-manifest.json'):
        updates[path] = OUT / 'stack-manifest.json'
    for path in (BASE / 'runtime/manifest.json', RUNTIME / 'manifest.json'):
        updates[path] = OUT / 'runtime-manifest.json'
    updates[BASE / 'boot-verification.json'] = OUT / 'boot-verification.json'
    installed_record = json.loads((BASE / 'installation.json').read_text())
    installed_record.update(kernel_sha256=stage['kernel_sha256'], initramfs_sha256=sha(image),
                            candidate_revision='predator-rust', reboot_required=True)
    write(OUT / 'installation.json', installed_record)
    updates[BASE / 'installation.json'] = OUT / 'installation.json'
    originals = []
    for index, path in enumerate(updates):
        saved = backup / str(index)
        shutil.copy2(path, saved)
        originals.append((path, saved))
    write(backup / 'files.json', {str(path): str(saved) for path, saved in originals})
    moved = False
    try:
        destination.rename(module_backup)
        moved = True
        prepared.rename(destination)
        subprocess.run(['depmod', RELEASE], check=True)
        for target, source in updates.items():
            replace(source, target)
    except BaseException:
        for target, saved in originals:
            replace(saved, target)
        if moved:
            if destination.exists():
                shutil.rmtree(destination)
            module_backup.rename(destination)
        raise
    (backup / 'modules').symlink_to(module_backup)
    stage.update(installed=True, reboot_required=True, running_kernel_changed=False,
                 predator_runtime_verified=False, rollback=str(backup))
    write(OUT / 'stage.json', stage)
    write(BASE / 'predator-support-installation.json', stage)
    print('Installed verified Rust-enabled manual kernel and Predator Sense. Reboot required; live modules untouched.')


if __name__ == '__main__':
    main()
