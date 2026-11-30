#!/usr/bin/python3
"""Use the matching Optimux CLI while preserving the packaged niri binary."""
import json
import os
from pathlib import Path
import runpy
import sys

if sys.argv[1:] == ['--session']:
    os.execv('/usr/local/bin/optimux-session', ['optimux-session'])
binary = Path('/usr/bin/niri')
try:
    config = json.loads(Path('/etc/optimux/system.json').read_text())
    runtime = Path(config['runtime'])
    runpy.run_path(str(runtime / 'session'))['verify']()
    binary = runtime / 'bin/niri'
    os.environ['OPTIMUS_MANUAL_RUNTIME'] = str(runtime)
    os.environ['OPTIMUX_PLATFORM_PROFILE'] = config['profile']
except (OSError, ValueError, RuntimeError, KeyError):
    pass
os.execv(binary, [str(binary), *sys.argv[1:]])
