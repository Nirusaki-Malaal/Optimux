#!/usr/bin/env python3
"""Launch through the active niri session's native GPU environment."""
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys

APP = '/home/nirusaki/.local/lib/optimus-control/optimus-control'
runtime = Path(os.environ.get('XDG_RUNTIME_DIR') or f'/run/user/{os.getuid()}')
display = os.environ.get('WAYLAND_DISPLAY')
candidates = []
for path in runtime.glob('niri.*.sock'):
    if display and not path.name.startswith('niri.' + display + '.'):
        continue
    try:
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(2)
            client.connect(str(path))
            pid, uid, _ = struct.unpack('3i', client.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
            if uid == os.getuid():
                candidates.append(path)
    except OSError:
        continue
if len(candidates) != 1:
    raise SystemExit('Open Optimus Control from the active niri desktop session.')
env = dict(os.environ,NIRI_SOCKET=str(candidates[0]))
if sys.argv[1:2] == ['--policy']:
    os.execve('/usr/bin/python3',['python3','/mnt/files/optimus-research/policy/service.py',*sys.argv[2:]],env)
if sys.argv[1:] == ['--status']:
    os.execve(APP,[APP,'--status'],env)
result = subprocess.run(['/opt/optimus-manual/bin/niri','msg','action','spawn','--','python3','/mnt/files/optimus-research/gpu-switch-ui/run.py'],env=env)
raise SystemExit(result.returncode)
