#!/usr/bin/env python3
"""Check or install the frozen panel-pairing diagnostic GRUB entry."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess

ROOT_UUID = "7590b841-c8ce-4a8b-92e0-83708395a416"
KERNEL_HASH = "61d6491eb5df5f459dcde87cc513952c7428472774ce5b791d820d394dd54d9b"
IMAGE_HASH = "e27eabf9dc3eb6761a671ebe0d22ef1b2e56ffd0e8d4375515542d1066f081c6"
CONFIG_HASH = "04abb43be5ec2d2f023a3b693ada4db3852b3418fbf23e1e77ade2a438fe70ca"
BASE = Path(__file__).resolve().parent
KERNEL = Path("/boot/optimus-discovery/vmlinuz-optimus-discovery-diagnostic-v3-7.3.4-arch1-2")
IMAGE = BASE / "initramfs-optimus-panel-pairing-7.3.4-arch1-2.img"
CONFIG = BASE / "custom.cfg"

def check_file(path, expected):
    with path.open("rb") as source:
        actual = hashlib.file_digest(source, "sha256").hexdigest()
    if actual != expected:
        raise RuntimeError(f"Unexpected file content at {path}")

def check_staged():
    check_file(KERNEL, KERNEL_HASH)
    check_file(IMAGE, IMAGE_HASH)
    check_file(CONFIG, CONFIG_HASH)
    subprocess.run(["grub-script-check", str(CONFIG)], check=True)
    if not Path("/boot/intel-ucode.img").is_file():
        raise RuntimeError("Missing Intel microcode image")
    for path in (KERNEL, Path("/boot/grub/grub.cfg")):
        mount = subprocess.check_output(
            ["findmnt", "-n", "-o", "TARGET,UUID", "-T", str(path)], text=True
        ).split()
        if mount != ["/", ROOT_UUID]:
            raise RuntimeError(f"Boot file layout differs from the staged GRUB entry at {path}")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true", help="install after all checks pass")
    args = parser.parse_args()
    check_staged()
    if not args.install:
        print("Staged kernel, image, GRUB syntax and boot filesystem checks passed.")
        print("Run with sudo and --install to check the active GRUB configuration and install.")
        return
    if os.geteuid() != 0:
        raise RuntimeError("Installation requires sudo in an administrator-capable terminal")
    if not Path("/usr/lib/modules/7.3.4-arch1-2/modules.dep").is_file():
        raise RuntimeError("Matching 7.3.4 root-filesystem module tree is missing. Run repair-modules.py first.")
    grub = Path("/boot/grub/grub.cfg").read_text()
    if 'source ${config_directory}/custom.cfg' not in grub:
        raise RuntimeError("Active GRUB configuration does not source the staged custom.cfg path")
    image_dest = Path("/boot") / IMAGE.name
    config_dest = Path("/boot/grub/custom.cfg")
    for path in (image_dest, config_dest):
        if path.exists() or path.is_symlink():
            raise RuntimeError(f"Destination already exists, inspect it before installation: {path}")
    if shutil.disk_usage("/boot").free < IMAGE.stat().st_size + 16 * 1024 * 1024:
        raise RuntimeError("Insufficient space in the boot filesystem")
    created = []
    try:
        for source, dest, digest in ((IMAGE, image_dest, IMAGE_HASH),
                                     (CONFIG, config_dest, CONFIG_HASH)):
            # Exclusive creation prevents replacement, including concurrent installs.
            with dest.open("xb") as output:
                created.append(dest)
                os.fchmod(output.fileno(), 0o644)
                with source.open("rb") as input_file:
                    shutil.copyfileobj(input_file, output)
                output.flush()
                os.fsync(output.fileno())
            check_file(dest, digest)
    except BaseException:
        for path in reversed(created):
            path.unlink()
        raise
    print("Installed diagnostic boot entry and initramfs.")
    print("Save work, then reboot and choose Arch Linux - Optimus panel pairing (7.3.4-arch1-2).")
    print("The pinned diagnostic kernel is 7.3.4-arch1-2.")
    print("If this entry fails, choose the normal Arch Linux entry at the next boot.")

if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error))
