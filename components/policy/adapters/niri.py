"""Niri observation adapter, isolated from the shared policy coordinator."""
from . import niri_executor as executor
import fcntl
import hashlib
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import threading
import time
from sensors import create_workloads
from observations import WorkloadTracker
from processes import process_info, nvidia_render_evidence
from x11 import X11Resolver
from runtime import NIRI,HELPER
from constants import EXCLUDED

BASE=Path(__file__).resolve().parents[1]
BACKEND_ID="niri"
API_VERSION=1

def compositor_context():
    # CLI/desktop launchers need not carry logind's session ID. Recover it from
    # the authenticated compositor, not the policy client's incidental session.
    with socket.socket(socket.AF_UNIX) as connection:
        connection.connect(os.environ['NIRI_SOCKET'])
        pid,uid,_=struct.unpack('3i',connection.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
    if uid!=os.getuid(): raise PermissionError('Compositor is not owned by this user')
    env=dict(item.split(b'=',1) for item in (Path('/proc')/str(pid)/'environ').read_bytes().split(b'\0') if b'=' in item)
    session=env.get(b'XDG_SESSION_ID')
    if session: os.environ['XDG_SESSION_ID']=session.decode()
    return os.pidfd_open(pid)


def query(name):
    p=subprocess.run([NIRI,'msg','--json',name],capture_output=True,text=True,timeout=3)
    if p.returncode: raise RuntimeError(p.stderr.strip() or 'Compositor unavailable')
    return json.loads(p.stdout)


class Events:
    """Capture stream with bounded reconnects and explicit child cleanup."""
    def __init__(self):
        self.lock=threading.Lock();self.casts=None;self.connected=False;self.process=None;self.stop=threading.Event()
    def close(self):
        self.stop.set()
        with self.lock:p=self.process
        if p is not None and p.poll() is None:
            try:p.terminate()
            except ProcessLookupError:pass
    def run(self):
        while not self.stop.is_set():
            p=None
            try:
                p=subprocess.Popen([sys.executable,str(BASE/'event_proxy.py'),str(os.getpid()),NIRI,'msg','--json','event-stream'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
                with self.lock:self.process=p;self.connected=True;self.casts=None
                for line in p.stdout:
                    event=json.loads(line)
                    if not isinstance(event,dict):raise ValueError('Invalid event shape')
                    if 'CastsChanged' in event:
                        casts=event['CastsChanged']
                        if not isinstance(casts,dict) or not isinstance(casts.get('casts'),list):raise ValueError('Invalid capture event')
                        with self.lock:self.casts=casts['casts']
            except (OSError,ValueError):pass
            finally:
                with self.lock:self.connected=False;self.casts=None;self.process=None
                if p is not None:
                    if p.stdout is not None:p.stdout.close()
                    if p.poll() is None:
                        try:p.terminate()
                        except ProcessLookupError:pass
                    try:p.wait(timeout=2)
                    except subprocess.TimeoutExpired:p.kill();p.wait()
            self.stop.wait(1)



class Observer(WorkloadTracker):
    def __init__(self,events):
        super().__init__(lambda pid: process_info(pid), lambda pid: nvidia_render_evidence(pid), create_workloads(lambda pid: process_info(pid)))
        self.events=events;self.lock=threading.RLock();self.x11=X11Resolver(process_info)
    def collect(self,rules):
        with self.lock:return self._collect(rules)
    def _collect(self,rules):
        started_at=time.monotonic()
        handoff=query('panel-switch-status');render=query('rendering-info');outputs=query('outputs');windows=self.x11.resolve(query('windows'))
        active=[(n,o) for n,o in outputs.items() if o.get('logical') is not None]
        internal=[(n,o) for n,o in active if n.startswith('eDP-')]
        blockers=[];route=None
        if len(internal)!=1: blockers.append('Need exactly one active laptop panel')
        else:
            name,panel=internal[0]
            output=next((o for o in render['outputs'] if o['output']==name),None)
            if not output: blockers.append('Panel renderer unavailable')
            else:
                vendor=Path('/sys/class/drm')/Path(output['scanout_device']).name/'device/vendor'
                route={'0x8086':'intel','0x10de':'nvidia'}.get(vendor.read_text().strip())
                if output.get('cross_gpu_composition') is not False: blockers.append('Display composition is not native')
        if handoff['phase'] not in ('idle','unbound') or handoff.get('error'): blockers.append('Panel handoff/recovery is unsettled')
        if handoff['phase']=='unbound' and route=='nvidia': blockers.append('Fresh NVIDIA session cannot bootstrap reverse handoff')
        if any(not n.startswith('eDP-') for n,_ in active): blockers.append('External display topology is not validated for Auto')
        adapters=set()
        for card in Path('/sys/class/drm').iterdir():
            if card.name.startswith('card') and card.name[4:].isdigit():
                try:adapters.add(str((card/'device').resolve(strict=True)))
                except OSError:pass
        if len(adapters)>2:blockers.append('Additional graphics adapter/eGPU is not validated for Auto')
        for prop in ('PreparingForSleep','PreparingForShutdown'):
            state=subprocess.run(['busctl','--system','--json=short','get-property','org.freedesktop.login1','/org/freedesktop/login1','org.freedesktop.login1.Manager',prop],capture_output=True,text=True,timeout=3)
            if state.returncode:
                blockers.append(prop+' observation unavailable')
            elif json.loads(state.stdout).get('data') is not False:
                blockers.append(prop+' is active or unknown')

        with self.events.lock:
            if not self.events.connected or self.events.casts is None: blockers.append('Capture observation unavailable')
            elif self.events.casts: blockers.append('Screen capture or remote display session exists')
        session=os.environ.get('XDG_SESSION_ID')
        if not session: blockers.append('Login session identity unavailable')
        else:
            r=subprocess.run(['loginctl','show-session',session,'-p','Active','-p','State','-p','LockedHint'],capture_output=True,text=True,timeout=3)
            fields=dict(line.split('=',1) for line in r.stdout.splitlines() if '=' in line)
            if r.returncode or fields.get('Active')!='yes' or fields.get('State')!='active' or fields.get('LockedHint')!='no':
                blockers.append('Session inactive, locked or closing')
        lids=list(Path('/proc/acpi/button/lid').glob('*/state'))
        if not lids or any('open' not in p.read_text().lower() for p in lids): blockers.append('Lid state closed or unavailable')
        ac_values=[]
        for supply in Path('/sys/class/power_supply').iterdir():
            try:
                if (supply/'type').read_text().strip() in ('Mains','USB','USB_C','USB_PD'):
                    ac_values.append((supply/'online').read_text().strip()=='1')
            except OSError: pass
        ac=any(ac_values) if ac_values else None
        workload=self.observe_workloads(windows,rules)
        panel_settings=None
        if len(internal)==1:
            o=internal[0][1];m=o['modes'][o['current_mode']]
            panel_settings=[m['width'],m['height'],m['refresh_rate'],o['logical']['scale']]
        generation=hashlib.sha256(json.dumps([os.environ['NIRI_SOCKET'],sorted(n for n,_ in active if not n.startswith('eDP-'))]).encode()).hexdigest()
        return dict(started_at=started_at,route=route,panel_settings=panel_settings,phase=handoff['phase'],generation=generation,ac=ac,inhibitors=blockers,
                    **workload)


def endpoint_name():
    return 'optimus-policy-'+Path(os.environ['NIRI_SOCKET']).name.split('.')[-2]+'.sock'

def available():
    return Path(os.environ['NIRI_SOCKET']).exists()

def discover(runtime_dir,display=None):
    candidates=[]
    for path in Path(runtime_dir).glob('niri.*.sock'):
        if display and not path.name.startswith('niri.'+display+'.'):continue
        try:
            with socket.socket(socket.AF_UNIX) as client:
                client.settimeout(1);client.connect(str(path))
                pid,uid,_=struct.unpack('3i',client.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
            if uid==os.getuid():candidates.append((path,pid))
        except OSError:continue
    if len(candidates)!=1:raise RuntimeError('Open Optimus Control from a supported desktop session.')
    path,pid=candidates[0]
    return dict(NIRI_SOCKET=str(path),WAYLAND_DISPLAY='.'.join(path.name.split('.')[1:-2]))

def spawn(argv,environment):
    return subprocess.run([NIRI,'msg','action','spawn','--',*argv],env=environment).returncode

def start_session(root,settings):
    from . import niri_session
    niri_session.start(root,settings)

def manual_switch_busy(runtime_dir=None):
    runtime_dir = runtime_dir or Path(os.environ.get('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}'))
    try:
        guard = (Path(runtime_dir)/'dmux-manual-switch.lock').open('r')
    except FileNotFoundError:
        return False
    with guard:
        try:
            fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(guard, fcntl.LOCK_UN)
    return False


def display_status():
    from runtime import installation_problem
    result=_display_status()
    problem=installation_problem()
    if problem:
        result['available_targets']=[]
        result['limitation']=problem
    return result


def _display_status():
    handoff=query('panel-switch-status');render=query('rendering-info');outputs=query('outputs')
    panels=[o for o in outputs.values() if o.get('logical') is not None and o['name'].startswith('eDP-')]
    if len(panels)!=1:raise RuntimeError('Need one active internal panel')
    panel=panels[0];name=panel['name']
    output=next(o for o in render['outputs'] if o['output']==name)
    vendor=(Path('/sys/class/drm')/Path(output['scanout_device']).name/'device/vendor').read_text().strip()
    route={'0x8086':'intel','0x10de':'nvidia'}.get(vendor)
    if route is None:raise RuntimeError('Unknown physical panel device')
    if handoff['phase']=='idle' and handoff['route']!=route:raise RuntimeError('Panel and coordinator route disagree')
    mode=panel['modes'][panel['current_mode']]
    pending=manual_switch_busy()
    allowed=not pending and not handoff.get('error') and (handoff['phase']=='idle' or handoff['phase']=='unbound' and route=='intel')
    return dict(route=route,phase=handoff['phase'],gpu='NVIDIA graphics' if route=='nvidia' else 'Intel integrated graphics',
                integrated_id='intel',discrete_id='nvidia',integrated_name='Intel',discrete_name='NVIDIA',
                available_targets=[target for target in ('intel','nvidia') if target!=route] if allowed else [],
                switch_in_progress=pending,
                limitation='A switch helper is still running; waiting for it to finish.' if pending else 'Start an Intel session before switching from this NVIDIA login.' if handoff['phase']=='unbound' and route=='nvidia' else None,
                output=name,refresh=f"{mode['refresh_rate']/1000:.0f} Hz",scale=f"{panel['logical']['scale']*100:.0f}%",
                resolution=f"{mode['width']} × {mode['height']}",native=output.get('cross_gpu_composition') is False,error=handoff.get('error'))

def manual_switch(target,log):
    from runtime import installation_problem
    problem=installation_problem()
    if problem:raise RuntimeError(problem)
    if target not in ('intel','nvidia'):raise ValueError('Invalid target GPU')
    with Path(log).open('a') as stream:
        # Independent log avoids broken GUI pipes interrupting a handoff.
        return subprocess.run([HELPER,target],stdin=subprocess.DEVNULL,stdout=stream,stderr=subprocess.STDOUT).returncode


def refresh_idle_binding(after_resume=False, runtime_dir=None):
    """Release a retired Intel binding without submitting a GPU handoff."""
    runtime = Path(runtime_dir or os.environ.get('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}'))
    ticket = query('panel-switch-status')
    retired = ticket.get('error') == 'kernel recovered to intel after error -19'
    if after_resume and not ticket.get('error') and ticket['phase'] in ('idle', 'unbound'):
        try:
            manifest = json.loads((Path(NIRI).resolve().parent.parent/'manifest.json').read_text())
        except (OSError, ValueError):
            manifest = {}
        if manifest.get('resume_reauthorization') is True:
            return {'state': 'reauthorized'}
    if not after_resume and not retired:
        return {'state': 'unchanged'}
    with (runtime/'dmux-manual-switch.lock').open('a') as guard:
        try:
            fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {'state': 'busy'}
        if query('panel-switch-status') != ticket:
            return {'state': 'deferred', 'reason': 'Handoff state changed'}
        if ticket['phase'] not in ('idle', 'unbound'):
            return {'state': 'deferred', 'reason': 'Handoff is unsettled'}
        before = display_status()
        if before['route'] != 'intel' or not before['native']:
            return {'state': 'deferred', 'reason': 'A settled native Intel panel is required'}
        if ticket['phase'] == 'unbound':
            return {'state': 'unbound'}
        if ticket.get('error') and not retired:
            return {'state': 'deferred', 'reason': 'Unrelated handoff error requires recovery'}
        if ticket['route'] != 'intel' or query('panel-switch-status') != ticket:
            return {'state': 'deferred', 'reason': 'Handoff state changed'}
        result = query('panel-switch-unbind')
        if result['phase'] != 'unbound':
            raise RuntimeError('Compositor did not release the retired binding')
        after = display_status()
        if (after['route'] != 'intel' or after['phase'] != 'unbound' or after['error'] or
                not after['native'] or any(before[key] != after[key]
                for key in ('output', 'resolution', 'refresh', 'scale'))):
            raise RuntimeError('Panel settings changed while releasing the retired binding')
        return {'state': 'refreshed', 'route': 'intel', 'gpu_switch_submitted': False}
