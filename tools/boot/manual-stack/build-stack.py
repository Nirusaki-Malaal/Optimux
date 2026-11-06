#!/usr/bin/env python3
"""Build and stage the manual-handoff kernel stack without installing it."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

BASE = Path(__file__).resolve().parent
RESEARCH = BASE.parent.parent
KERNEL = RESEARCH / "kernel-handoff/build-cache/linux-7.3.4"
BUILD = RESEARCH / "kernel-handoff/build-cache/manual-kernel"
NVIDIA = RESEARCH / "nvidia-driver-work"
CORE = RESEARCH / "kernel-handoff/core"
STAGE = BASE / "module-root"
ENV = os.environ.copy()
ENV["PATH"] = str(RESEARCH / "kernel-handoff/build-cache/host-tools/usr/bin") + os.pathsep + ENV["PATH"]
# Keep Rust support detectable when refreshing the manual kernel for Predator Sense.
if Path('/usr/local/lib/predator-sense/bindgen').is_file():
    ENV['PATH'] = '/usr/local/lib/predator-sense' + os.pathsep + ENV['PATH']

def run(command, log):
    with (RESEARCH / "validation" / log).open("w") as output:
        subprocess.run([str(value) for value in command], env=ENV,
                       stdout=output, stderr=subprocess.STDOUT, check=True)

def sha(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()

def build_id(path):
    output = subprocess.check_output(["readelf", "-n", str(path)], text=True)
    ids = re.findall(r"Build ID: ([0-9a-f]+)", output)
    if len(ids) != 1:
        raise RuntimeError(f"Expected one ELF build ID at {path}")
    return ids[0]

def main():
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            args = (proc / "cmdline").read_bytes().split(b"\0")
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
        if args and Path(os.fsdecode(args[0])).name in ("make", "gmake") and any(
                os.fsencode(str(BUILD)) in arg for arg in args):
            raise RuntimeError("The kernel build is still active. Collect its completion before staging.")
    # The kernel build is owned by its existing execution session. Avoid
    # overlapping make invocations on that build directory.
    image = BUILD / "arch/x86/boot/bzImage"
    for path in (image, BUILD / "Module.symvers", BUILD / "modules.order"):
        if not path.is_file():
            raise RuntimeError(f"Kernel build has yet to produce {path}")
    release = (BUILD / "include/config/kernel.release").read_text().strip()
    if release != "7.3.4-optimus-manual":
        raise RuntimeError(f"Unexpected kernel release {release}")
    if (BASE / "stack-manifest.json").exists() or STAGE.exists():
        raise RuntimeError("Staged stack already exists. Inspect its evidence before rebuilding.")

    run(["python3", RESEARCH / "patches-nvidia/verify_series.py"],
        "manual-stack-nvidia-source.log")
    run(["python3", RESEARCH / "kernel-handoff/registry/verify.py", "--apply"],
        "manual-stack-registry-source.log")
    # Apply the queued registry follow-up after the original kernel build
    # has finished, then incrementally refresh kernel exports and modules.
    run(["make", "-C", KERNEL, f"O={BUILD}", "-j8", "bzImage", "modules"],
        "manual-stack-kernel-refresh.log")
    run(["make", "-C", NVIDIA, "-j4", "modules",
         f"SYSSRC={KERNEL}", f"SYSOUT={BUILD}",
         f"DATE=date -r {NVIDIA / 'version.mk'}"],
        "manual-stack-nvidia-build.log")
    # Match NVIDIA modpost to the same complete kernel exports. The
    # coordinator's registry dependencies come from the patched kernel.
    run(["make", "-C", KERNEL, f"O={BUILD}", f"M={CORE}", "-j4", "W=1", "modules"],
        "manual-stack-coordinator-build.log")
    run(["make", "-C", KERNEL, f"O={BUILD}", f"INSTALL_MOD_PATH={STAGE}", "INSTALL_MOD_STRIP=1",
         "modules_install"], "manual-stack-kernel-stage.log")
    destination = STAGE / "lib/modules" / release / "updates/optimus-manual"
    destination.mkdir(parents=True)
    artifacts = {}
    for name, source in (
        ("nvidia", NVIDIA / "kernel-open/nvidia.ko"),
        ("nvidia-modeset", NVIDIA / "kernel-open/nvidia-modeset.ko"),
        ("nvidia-drm", NVIDIA / "kernel-open/nvidia-drm.ko"),
        ("nvidia-uvm", NVIDIA / "kernel-open/nvidia-uvm.ko"),
        ("drm_handoff", CORE / "drm_handoff.ko"),
        ("drm_handoff_control", CORE / "drm_handoff_control.ko"),
    ):
        version = subprocess.check_output(
            ["modinfo", "-F", "vermagic", str(source)], text=True).split()[0]
        if version != release:
            raise RuntimeError(f"Module kernel mismatch for {name}: {version}")
        target = destination / source.name
        shutil.copy2(source, target)
        artifacts[name] = {"sha256": sha(target), "elf_build_id": build_id(target),
                           "path": str(target)}
    run(["depmod", "-b", STAGE, release], "manual-stack-depmod.log")
    for name, entry in artifacts.items():
        resolved = subprocess.check_output(
            ["modinfo", "-b", str(STAGE), "-k", release, "-F", "filename", name],
            text=True).strip()
        if Path(resolved).resolve() != Path(entry["path"]).resolve():
            raise RuntimeError(f"Incorrect staged module resolution for {name}")
    target_kernel = BASE / ("vmlinuz-" + release)
    shutil.copy2(image, target_kernel)
    manifest = {
        "kernel": release, "kernel_sha256": sha(target_kernel),
        "config_sha256": sha(BUILD / ".config"),
        "module_root": str(STAGE), "modules": artifacts,
        "installed": False, "physical_handoffs": 0,
        "requires_nvidia_vblank": True,
    }
    (BASE / "stack-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"Staged matching {release} kernel, complete module tree and six handoff modules.")

if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error))
