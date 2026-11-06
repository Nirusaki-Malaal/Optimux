#!/usr/bin/python3
"""Capture the actual renderer of a child launched by niri; no GPU selection overrides."""
from pathlib import Path
import json
import os
import subprocess
import sys
import time

if len(sys.argv) != 2:
    raise SystemExit('usage: capture-client.py OUTPUT')
p = subprocess.run([str(Path(__file__).with_name('probe'))], capture_output=True, text=True, timeout=15)
result = {'observed_unix':time.time(),'pid':os.getpid(),'parent_pid':os.getppid(),
    'boot_id':Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
    'exit_status':p.returncode,'probe_output':p.stdout,'stderr':p.stderr,
    'gpu_environment':{key:os.environ.get(key) for key in ['DRI_PRIME','__NV_PRIME_RENDER_OFFLOAD','__GLX_VENDOR_LIBRARY_NAME']},
    'gpu_selection_overridden_by_probe':False,'hardware_switch_triggered':False}
path=Path(sys.argv[1]);tmp=path.with_name(path.name+'.tmp')
with tmp.open('x') as f:json.dump(result,f,indent=2)
tmp.replace(path)
raise SystemExit(p.returncode)
