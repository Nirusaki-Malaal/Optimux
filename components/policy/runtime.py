"""Relocatable installation paths shared by policy and compositor integration."""
import os
from pathlib import Path

ROOT=Path(os.environ.get('OPTIMUS_CONTROL_ROOT',Path(__file__).resolve().parent.parent)).resolve()
MANUAL=Path(os.environ.get('OPTIMUS_MANUAL_RUNTIME','/opt/optimus-manual'))
NIRI=str(MANUAL/'bin/niri')
HELPER=str(ROOT/'libexec/switch-helper' if (ROOT/'libexec/switch-helper').is_file() else MANUAL/'bin/switch-test')
X11_PROBE=Path(os.environ.get('OPTIMUS_X11_PROBE',ROOT/'libexec/x11-probe'))
if not X11_PROBE.exists() and 'OPTIMUS_X11_PROBE' not in os.environ:
    X11_PROBE=Path.home()/'.local/lib/optimus-control/x11-probe'
NVML_BINDINGS=Path(os.environ.get('OPTIMUS_NVML_BINDINGS',ROOT/'vendor'))
if not (NVML_BINDINGS/'pynvml.py').is_file() and 'OPTIMUS_NVML_BINDINGS' not in os.environ:
    NVML_BINDINGS=Path.home()/'.cache/optimus-research/policy-python'
SHELL_PARTICIPANT=os.environ.get('OPTIMUS_SHELL_PARTICIPANT','noctalia')


def installation_problem(root=None,sysroot=Path('/')):
    """Read module notes without opening a GPU, including before the first reboot."""
    import json
    root=MANUAL if root is None else Path(root)
    try:
        manifest=json.loads((root/'manifest.json').read_text())
    except (OSError,ValueError):
        return None  # Legacy runtimes retain their own admission checks.
    records=manifest.get('kernel_modules')
    if not records:return None
    if manifest.get('kernel')!=os.uname().release:
        return 'Reboot into the kernel matching the installed Optimux modules'
    from power_status import build_id
    for name,record in records.items():
        note=sysroot/'sys/module'/name.replace('-','_')/'notes/.note.gnu.build-id'
        if build_id(note)!=record['elf_build_id']:
            return 'Reboot required to load the matching Optimux module: '+name
    return None
