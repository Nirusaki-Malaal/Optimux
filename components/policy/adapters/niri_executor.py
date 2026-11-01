"""Guarded automatic executor. Requires a fresh operator-validated round trip."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
from runtime import NIRI,HELPER,SHELL_PARTICIPANT
from contracts import validate_reports


def identity():
    pid=int(Path(os.environ['NIRI_SOCKET']).name.split('.')[-2])
    with Path(f'/proc/{pid}/exe').open('rb') as f:
        digest=hashlib.file_digest(f,'sha256').hexdigest()
    return dict(boot_id=Path('/proc/sys/kernel/random/boot_id').read_text().strip(),pid=pid,
                niri_sha256=digest,kernel=os.uname().release)


def query(name):
    p=subprocess.run([NIRI,'msg','--json',name],capture_output=True,text=True,timeout=3,check=True)
    return json.loads(p.stdout)

def desktop_ready(target, before, allow_unbound=False):
    handoff=query('panel-switch-status')
    normal=handoff.get('phase')=='idle' and handoff.get('route')==target
    bootstrap=allow_unbound and handoff.get('phase')=='unbound' and target=='intel'
    if not (normal or bootstrap) or handoff.get('error'):return False
    outputs=query('outputs');render=query('rendering-info')
    panels=[o for o in outputs.values() if o.get('logical') is not None and o['name'].startswith('eDP-')]
    if len(panels)!=1:return False
    panel=panels[0];mode=panel['modes'][panel['current_mode']]
    if (mode['width'],mode['height'],mode['refresh_rate'],panel['logical']['scale'])!=tuple(before):return False
    route=next((o for o in render['outputs'] if o['output']==panel['name']),{})
    if route.get('cross_gpu_composition') is not False:return False
    desired=render['default_render_device']
    if route.get('composition_render_device')!=desired:return False
    expected_vendor='0x10de' if target=='nvidia' else '0x8086'
    card=Path(route.get('scanout_device','')).name
    if (Path('/sys/class/drm')/card/'device/vendor').read_text().strip()!=expected_vendor:return False
    if SHELL_PARTICIPANT=='none':return True
    if SHELL_PARTICIPANT!='noctalia':raise ValueError('Unknown shell participant')
    shells=[]
    for proc in Path('/proc').iterdir():
        if not proc.name.isdecimal():continue
        try:
            if proc.stat().st_uid!=os.getuid() or (proc/'exe').resolve()!=Path('/usr/bin/noctalia').resolve():continue
            env=dict(item.split(b'=',1) for item in (proc/'environ').read_bytes().split(b'\0') if b'=' in item)
            if env.get(b'WAYLAND_DISPLAY')!=os.fsencode(os.environ.get('WAYLAND_DISPLAY','')):continue
            nodes={os.readlink(fd) for fd in (proc/'fd').iterdir()}
            shells.append(desired in nodes)
        except OSError:continue
    if shells!=[True]:return False
    # A live IPC reply checks readiness, not just that a process was spawned.
    response=subprocess.run(['/usr/bin/noctalia','msg','config-get','desktop_widgets'],capture_output=True,text=True,timeout=3)
    return response.returncode==0

def execute(target,before,expected_identity,log):
    if identity()!=expected_identity:raise RuntimeError('Commissioned compositor identity changed')
    rendering=query('rendering-info');outputs=query('outputs')
    panels=[o for o in outputs.values() if o.get('logical') is not None and o['name'].startswith('eDP-')]
    if len(panels)!=1:raise RuntimeError('Current panel is unavailable before submission')
    current_output=next((o for o in rendering['outputs'] if o['output']==panels[0]['name']),{})
    card=Path(current_output.get('scanout_device','')).name
    vendor=(Path('/sys/class/drm')/card/'device/vendor').read_text().strip()
    source={'0x8086':'intel','0x10de':'nvidia'}.get(vendor)
    if source is None or source==target or not desktop_ready(source,before,allow_unbound=True):
        raise RuntimeError('Source route or shell is not ready before submission')
    with Path(log).open('a') as output:
        result=subprocess.run([HELPER,target],stdin=subprocess.DEVNULL,stdout=output,stderr=output)
    if result.returncode:raise RuntimeError('Switch helper failed; inspect the switch report and activity log')
    # The helper may return while its pidfd shell-restart watcher is still waiting.
    deadline=time.monotonic()+45
    while time.monotonic()<deadline:
        if identity()!=expected_identity:raise RuntimeError('Compositor changed during handoff')
        try:
            if desktop_ready(target,before):return
        except (OSError,subprocess.SubprocessError):
            # Renderer/socket teardown can briefly precede the replacement shell.
            # Keep the promised readiness window, without retrying the switch.
            pass
        time.sleep(.5)
    raise RuntimeError('Route or shell readiness was not verified after the handoff')
