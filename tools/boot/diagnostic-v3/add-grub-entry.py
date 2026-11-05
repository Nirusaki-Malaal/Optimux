#!/usr/bin/env python3
"""Install a separate discovery test entry without changing GRUB's default."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
VERSION = '7.3.4-arch1-2'
TITLE = 'Arch Linux - Optimus diagnostic v3 (7.3.4-arch1-2)'
IMAGE = f'initramfs-optimus-discovery-diagnostic-v3-{VERSION}.img'
KERNEL = f'vmlinuz-optimus-discovery-diagnostic-v3-{VERSION}'
KERNEL_DIRECTORY = 'optimus-discovery'
ENTRY_ID = 'optimus-discovery-diagnostic-v3'
OLD_IDS = {'optimus-discovery-test', 'optimus-discovery-diagnostic-v2'}
MARKER = '# Managed by optimus-research discovery boot test'


def remove_test_entries(config):
    """Remove only known research entries, preserving all other text exactly."""
    def replace(match):
        entry = match.group()
        identity = re.search(r'--id\s+(optimus-discovery-[\w-]+)(?=\s|$)', entry.splitlines()[0])
        if identity is None or identity[1] not in OLD_IDS | {ENTRY_ID}:
            return entry
        if "menuentry 'Arch Linux - Optimus " not in entry.splitlines()[0]:
            raise RuntimeError('Recognized test ID has an unexpected title; refusing removal.')
        if not re.search(r'^\s*linux\s+\S*/vmlinuz-optimus-discovery-', entry, re.M):
            raise RuntimeError('Recognized test ID has an unexpected kernel; refusing removal.')
        return ''
    return re.sub(r'^menuentry [^\n]*\n.*?^\}\n?', replace, config, flags=re.M | re.S)


def make_entry(config):
    # Generated Linux entries close at column zero. Nested statements are indented.
    entries = re.findall(r'^menuentry [^\n]*\n.*?^\}', config, re.M | re.S)
    matches = [entry for entry in entries
               if re.search(r'^\s*linux\s+\S*/?vmlinuz-linux\s', entry, re.M)
               and re.search(r'^\s*initrd\s+.*(?:^|/)initramfs-linux\.img(?:\s|$)', entry, re.M)]
    if len(matches) != 1:
        raise RuntimeError('Expected exactly one normal top-level Linux entry; refusing to guess.')
    entry = matches[0]
    entry = re.sub(r'^menuentry [^\n]*',
                   f"menuentry '{TITLE}' --class arch --class gnu-linux --class os --id optimus-discovery-diagnostic-v3 {{",
                   entry, count=1)
    entry, count = re.subn(r'(^\s*linux\s+\S*?)vmlinuz-linux(?=\s)',
                           lambda m: m[1] + KERNEL_DIRECTORY + '/' + KERNEL, entry, flags=re.M)
    if count != 1:
        raise RuntimeError('Ambiguous kernel line.')
    entry, count = re.subn(r'(?<=/)initramfs-linux\.img(?=\s|$)', IMAGE, entry)
    if count != 1:
        raise RuntimeError('Ambiguous initramfs path.')
    entry = re.sub(r'^(\s*linux\s+[^\n]*)', r'\1 drm.debug=0x2', entry, count=1, flags=re.M)
    return entry + '\n'


def run(*args):
    return subprocess.run(args, check=True, text=True, capture_output=True).stdout


def main():
    if os.geteuid() != 0:
        raise SystemExit('Run this script with sudo.')
    manifest = json.loads((HERE / 'image-manifest.json').read_text())
    image = Path('/boot') / IMAGE
    source_image = HERE / IMAGE
    if hashlib.sha256(source_image.read_bytes()).hexdigest() != manifest['image_sha256']:
        raise RuntimeError('Local diagnostic image hash mismatch.')
    if not image.exists():
        shutil.copyfile(source_image, image)
        image.chmod(0o644)
    if hashlib.sha256(image.read_bytes()).hexdigest() != manifest['image_sha256']:
        raise RuntimeError('The /boot test image does not match the verified image.')
    if f'version {VERSION} ' not in run('file', '/boot/vmlinuz-linux'):
        raise RuntimeError('Installed kernel changed; this image requires kernel ' + VERSION)
    defaults = Path('/etc/default/grub').read_text()
    if not re.search(r'^GRUB_DEFAULT=["\']?0["\']?\s*$', defaults, re.M):
        raise RuntimeError('GRUB default changed; refusing to alter the boot configuration.')
    config = Path('/boot/grub/grub.cfg')
    hook = Path('/etc/grub.d/44_optimus_discovery_diagnostic_v3')
    marker = MARKER
    if hook.exists() and marker not in hook.read_text():
        raise RuntimeError('An unrelated custom entry already exists at ' + str(hook))
    original_config = config.read_bytes()
    original_text = original_config.decode()
    cleaned_text = remove_test_entries(original_text)
    entry = make_entry(original_text)
    content = '#!/bin/sh\n' + marker + "\ncat <<'OPTIMUS_ENTRY_EOF'\n" + entry + 'OPTIMUS_ENTRY_EOF\n'
    backup = Path(tempfile.mkdtemp(prefix='optimus-grub-' + time.strftime('%Y%m%d-%H%M%S-'), dir='/boot/grub'))
    shutil.copy2(config, backup / 'grub.cfg')
    old_hook = hook.read_bytes() if hook.exists() else None
    old_mode = hook.stat().st_mode & 0o777 if hook.exists() else None
    retired_hooks = []
    for name in ['42_optimus_discovery', '43_optimus_discovery_diagnostic_v2']:
        old = Path('/etc/grub.d') / name
        if old.exists():
            if old.is_symlink() or marker not in old.read_text():
                raise RuntimeError('Refusing to remove an unrecognized hook: ' + str(old))
            retired_hooks.append((old, old.read_bytes(), old.stat().st_mode & 0o777))
            shutil.copy2(old, backup / name)
    pinned_directory = Path('/boot') / KERNEL_DIRECTORY
    if pinned_directory.is_symlink():
        raise RuntimeError('Pinned kernel directory must not be a symlink.')
    pinned_directory.mkdir(mode=0o755, exist_ok=True)
    pinned = pinned_directory / KERNEL
    if pinned.exists() and pinned.read_bytes() != Path('/boot/vmlinuz-linux').read_bytes():
        raise RuntimeError('A different pinned test kernel already exists.')
    # The original installer placed this in 10_linux's automatic scan path.
    # Remove only that exact matching copy after preserving it below /boot.
    legacy_pinned = Path('/boot') / KERNEL
    if legacy_pinned.exists() and legacy_pinned.read_bytes() != Path('/boot/vmlinuz-linux').read_bytes():
        raise RuntimeError('The old top-level test kernel differs; refusing to remove it.')
    shutil.copyfile('/boot/vmlinuz-linux', pinned)
    pinned.chmod(0o644)
    if legacy_pinned.exists():
        legacy_pinned.unlink()
    candidate = backup / 'grub.cfg.candidate'
    try:
        hook.write_text(content)
        hook.chmod(0o755)
        for old, _, _ in retired_hooks:
            old.unlink()
        # Preserve everything except the explicitly recognized test entries.
        # The hook retains only the current test on future grub-mkconfig runs.
        suffix = ('\n' + marker + '\n' + entry).encode()
        candidate.write_bytes(cleaned_text.encode() + suffix)
        run('grub-script-check', str(candidate))
        generated = candidate.read_text()
        if generated.count('--id optimus-discovery-diagnostic-v3') != 1:
            raise RuntimeError('Generated configuration does not have exactly one test entry.')
        if any(re.search(r'--id\s+' + re.escape(identity) + r'(?=\s|$)', generated)
               for identity in OLD_IDS):
            raise RuntimeError('An obsolete test entry remains; refusing to install.')
        if config.read_bytes() != original_config:
            raise RuntimeError('GRUB configuration changed during installation; refusing to overwrite it.')
        candidate.chmod(0o600)
        os.replace(candidate, config)
    except BaseException:
        for old, raw, mode in retired_hooks:
            old.write_bytes(raw)
            old.chmod(mode)
        if old_hook is None:
            hook.unlink(missing_ok=True)
        else:
            hook.write_bytes(old_hook)
            hook.chmod(old_mode)
        raise
    print('Added: ' + TITLE)
    # Archive obsolete copies only after the new configuration is installed.
    # Never remove a file still referenced by the active configuration.
    for basename in [f'initramfs-optimus-discovery-{VERSION}.img',
                     f'initramfs-optimus-discovery-diagnostic-v2-{VERSION}.img',
                     f'vmlinuz-optimus-discovery-{VERSION}',
                     f'vmlinuz-optimus-discovery-diagnostic-v2-{VERSION}']:
        parent = Path('/boot') if basename.startswith('initramfs-') else pinned_directory
        obsolete = parent / basename
        if basename not in generated and obsolete.is_file() and not obsolete.is_symlink():
            try:
                shutil.move(str(obsolete), str(backup / basename))
            except OSError as error:
                print('Entry installed; obsolete file could not be archived: ' + str(error))
    print('Removed obsolete v1/v2 entries and generation hooks; old boot files archived when unused.')
    print('Normal default entry preserved. Backup: ' + str(backup / 'grub.cfg'))
    print('Reboot and select the Optimus discovery test entry manually.')


if __name__ == '__main__':
    main()
