#!/usr/bin/env python3
"""Restore the saved diagnostic kernel module directory after a kernel upgrade."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

BASE = Path(__file__).resolve().parent
VERSION = "7.3.4-arch1-2"
SOURCE = BASE / "module-root/lib/modules" / VERSION
TARGET = Path("/usr/lib/modules") / VERSION

def verify(tree, expected):
    actual = {}
    for path in tree.rglob("*"):
        if path.is_symlink():
            raise RuntimeError(f"Unexpected symlink {path}")
        if path.is_file():
            with path.open("rb") as file:
                actual[str(path.relative_to(tree))] = hashlib.file_digest(file, "sha256").hexdigest()
    if actual != expected:
        raise RuntimeError(f"Module tree differs from saved manifest at {tree}")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true")
    args = parser.parse_args()
    expected = json.loads((BASE / "module-tree-manifest.json").read_text())
    verify(SOURCE, expected)
    for name in ("kernel/fs/fat/vfat.ko.zst", "kernel/fs/ntfs3/ntfs3.ko.zst",
                 "updates/optimus-panel-pairing/nvidia.ko"):
        module = SOURCE / name
        version = subprocess.check_output(["modinfo", "-F", "vermagic", str(module)], text=True)
        if version.split()[0] != VERSION:
            raise RuntimeError(f"Wrong module kernel version at {module}")
    manifest = json.loads((BASE / "image-manifest.json").read_text())
    for name, record in manifest["modules"].items():
        key = f"updates/optimus-panel-pairing/{name}.ko"
        if expected.get(key) != record["sha256"]:
            raise RuntimeError(f"Driver differs from the diagnostic image for {name}")
    if not args.install:
        print(f"Verified {len(expected)} saved files and diagnostic module versions.")
        return
    if os.geteuid() != 0:
        raise RuntimeError("Run with sudo in the normal system terminal")
    if TARGET.exists() or TARGET.is_symlink():
        raise RuntimeError(f"Destination already exists. Inspect it before repair: {TARGET}")
    if shutil.disk_usage(TARGET.parent).free < 2 * sum(
            path.stat().st_size for path in SOURCE.rglob("*") if path.is_file()):
        raise RuntimeError("Insufficient disk space for staged repair")
    temporary = Path(tempfile.mkdtemp(prefix=".optimus-module-repair-", dir=TARGET.parent))
    try:
        stage = temporary / VERSION
        shutil.copytree(SOURCE, stage)
        verify(stage, expected)
        for root, dirs, files in os.walk(stage):
            os.chmod(root, 0o755)
            for name in files:
                os.chmod(Path(root) / name, 0o644)
        # The destination must still be absent. This version directory is
        # published only after the complete saved tree has been verified.
        if TARGET.exists() or TARGET.is_symlink():
            raise RuntimeError("Destination appeared during repair")
        stage.rename(TARGET)
    finally:
        shutil.rmtree(temporary)
    print(f"Restored {TARGET}")
    print("Matching vfat, ntfs3 and diagnostic NVIDIA modules are available.")
    print("Save work before retrying the Optimus panel pairing boot entry.")

if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error))
