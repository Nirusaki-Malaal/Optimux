#!/usr/bin/env python3
"""Start the installed UI or policy in the current desktop session."""
import json
import os
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parent.parent
config=json.loads((ROOT/'installation.json').read_text())
runtime=config['runtime']
runtime=ROOT/'runtime' if runtime=='@release/runtime' else Path(runtime)
sys.path.insert(0,str(ROOT/'policy'))
from session_backend import session_backend
selected_backend=session_backend(config['backend'])
env=dict(os.environ,OPTIMUS_CONTROL_ROOT=str(ROOT),OPTIMUS_BACKEND=selected_backend,
         OPTIMUS_MANUAL_RUNTIME=str(runtime),OPTIMUS_SHELL_PARTICIPANT='none' if selected_backend=='kwin' else config['shell'],
         OPTIMUS_SHELL_TOOLS=str(ROOT/'plugins/noctalia'),OPTIMUS_X11_PROBE=str(ROOT/'libexec/x11-probe'),
         OPTIMUS_NVML_BINDINGS=str(ROOT/'vendor'),OPTIMUS_POLICY_SERVICE=str(ROOT/'policy/service.py'),
         OPTIMUS_BACKEND_CLI=str(ROOT/'policy/backend_cli.py'))
env['OPTIMUS_TELEMETRY_PROFILE']=config.get('telemetry','intel-nvidia')
base=Path(env.get('XDG_RUNTIME_DIR',f'/run/user/{os.getuid()}'))
os.environ.update(env);sys.path.insert(0,str(ROOT/'policy'))
if sys.argv[1:2] == ['--terminal'] and [arg for arg in sys.argv[2:] if arg != '--json'] == ['compatibility']:
    from terminal import main
    raise SystemExit(main(sys.argv[2:]) or 0)
from platform_profiles import session_profile
profile=session_profile(ROOT,config)
env.pop('OPTIMUX_PLATFORM_PROFILE',None)
if profile:env['OPTIMUX_PLATFORM_PROFILE']=str(profile)
if sys.argv[1:2]==['--terminal']:
    os.environ.update(env)
    from terminal import main
    try:raise SystemExit(main(sys.argv[2:]) or 0)
    except (OSError, ValueError, RuntimeError) as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1)
from adapters import load
adapter=load(selected_backend);env.update(adapter.discover(base,env.get('WAYLAND_DISPLAY')))
env.setdefault('XDG_RUNTIME_DIR',str(base))
if sys.argv[1:2]==['--policy']:
    os.execve(sys.executable,[sys.executable,str(ROOT/'policy/service.py'),*sys.argv[2:]],env)
if sys.argv[1:]==['--status']:
    os.execve(sys.executable,[sys.executable,str(ROOT/'policy/backend_cli.py'),'status'],env)
if sys.argv[1:]==['--gui-child']:
    state=Path(env.get('XDG_STATE_HOME',Path.home()/'.local/state'))/'optimus-control';state.mkdir(parents=True,exist_ok=True)
    with (state/'ui.log').open('a') as log:os.dup2(log.fileno(),1);os.dup2(log.fileno(),2)
    binary=ROOT/'bin/optimus-control-gui';os.execve(binary,[str(binary)],env)
raise SystemExit(adapter.spawn([sys.executable,str(ROOT/'bin/optimus-control'),'--gui-child'],env))
