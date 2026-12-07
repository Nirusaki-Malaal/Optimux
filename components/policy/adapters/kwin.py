"""KWin display observation. Automatic actuation stays explicitly inhibited."""
import ast
import json
import os
from pathlib import Path
import re
from types import SimpleNamespace
import subprocess
import threading
import time

API_VERSION=1
BACKEND_ID='kwin'
AUTO_SUPPORTED=False
MANUAL_SUPPORTED=True
LIMITATION='Experimental KWin manual switching; physical validation is pending. Auto is disabled.'


def decode_reply(text):
    number=re.fullmatch(r'\(uint(?:32|64) ([0-9]+),\)\s*',text)
    if number:return int(number.group(1))
    values=ast.literal_eval(text)
    if not isinstance(values,tuple) or len(values)!=1:raise ValueError('Invalid D-Bus reply')
    return values[0]


def bus(destination,path,method,*arguments):
    result=subprocess.run(['gdbus','call','--session','--dest',destination,'--object-path',path,
                           '--method',method,*map(str,arguments)],capture_output=True,text=True,timeout=8 if method.rsplit('.',1)[-1] in ('probeRoundtrip','probeScanout','preflight') else 3,check=True)
    return decode_reply(result.stdout)


def query():
    value=json.loads(bus('org.kde.KWin','/org/optimux/Handoff','org.optimux.Handoff1.status'))
    if not isinstance(value,dict) or value.get('api_version')!=1 or value.get('backend')!='kwin':
        raise RuntimeError('The patched KWin observation API is unavailable')
    from handoff_capabilities import capabilities
    features=capabilities()
    value['software_adoption_supported']=features['software_adoption']
    if not features['software_adoption']:
        value['controller_ready']=False
        value['controller_error']=features['error']
    return value


def connection_identity():
    owner=bus('org.freedesktop.DBus','/org/freedesktop/DBus','org.freedesktop.DBus.GetNameOwner','org.kde.KWin')
    user=bus('org.freedesktop.DBus','/org/freedesktop/DBus','org.freedesktop.DBus.GetConnectionUnixUser',owner)
    if user!=os.getuid():raise PermissionError('KWin belongs to another user')
    process=int(bus('org.freedesktop.DBus','/org/freedesktop/DBus','org.freedesktop.DBus.GetConnectionUnixProcessID',owner))
    return process,owner


def pid():
    return connection_identity()[0]


def identity():
    process,owner=connection_identity()
    return dict(boot_id=Path('/proc/sys/kernel/random/boot_id').read_text().strip(),pid=process,
                dbus_owner=owner,kernel=os.uname().release)


def compositor_context():
    return os.pidfd_open(pid())


def endpoint_name():
    return f'optimus-policy-kwin-{pid()}.sock'


def available():
    return query().get('session_active') is True


def discover(runtime_dir,display=None):
    process=pid()
    arguments=Path(f'/proc/{process}/cmdline').read_bytes().split(b'\0')
    if b'--socket' in arguments:
        display=arguments[arguments.index(b'--socket')+1].decode()
    if not display:raise RuntimeError('KWin Wayland socket is unavailable')
    return dict(WAYLAND_DISPLAY=display,DBUS_SESSION_BUS_ADDRESS=f'unix:path={Path(runtime_dir)/"bus"}',
                OPTIMUS_BACKEND='kwin',OPTIMUS_SHELL_PARTICIPANT='none')


def spawn(argv,environment):
    subprocess.Popen(argv,env=environment,stdin=subprocess.DEVNULL,start_new_session=True)
    return 0


def start_session(root,settings):
    raise RuntimeError('Select Plasma (Optimux Test) in the login screen')


def display_status():
    from runtime import installation_problem
    result=_display_status()
    problem=installation_problem()
    if problem:
        result['available_targets']=[]
        result['limitation']=problem
    return result


def _display_status():
    state=query()
    response=subprocess.run(['kscreen-doctor','-j'],capture_output=True,text=True,timeout=3,check=True)
    panels=[output for output in json.loads(response.stdout)['outputs']
            if output.get('enabled') is True and output.get('connected') is True
            and (output.get('type')==7 or output.get('name','').startswith('eDP-'))]
    if len(panels)!=1:raise RuntimeError('Need exactly one active internal KDE panel')
    panel=panels[0]
    mode=next(item for item in panel['modes'] if item['id']==panel['currentModeId'])
    route=state.get('route','unknown')
    from adapters.kwin_manual import busy
    pending=busy()
    allowed=state.get('manual_api')==2 and state.get('experimental_enabled') is True and state.get('controller_ready') is True and state.get('session_active') is True and not state.get('busy') and not pending and state.get('phase') in ('idle','unbound') and (state.get('bound') or route=='intel')
    return dict(backend='kwin',route=route,phase=state.get('phase','unknown'),
                gpu='NVIDIA graphics' if route=='nvidia' else 'Intel integrated graphics' if route=='intel' else 'Unknown GPU',
                integrated_id='intel',discrete_id='nvidia',integrated_name='Intel',discrete_name='NVIDIA',
                available=state.get('session_active') is True,available_targets=[target for target in ('intel','nvidia') if target!=route] if allowed else [],
                switch_in_progress=pending or state.get('busy') is True,native=state.get('native') is True,
                output=panel['name'],refresh=f'{mode["refreshRate"]:.0f} Hz',scale=f'{panel["scale"]*100:.0f}%',
                resolution=f'{mode["size"]["width"]} × {mode["size"]["height"]}',
                limitation=LIMITATION if state.get('manual_api')==2 else 'Login to Plasma (Optimux Test) with the matching updated KWin runtime to enable manual switching.',error=state.get('error') or state.get('controller_error') or None)


class Events:
    """No workload/capture stream is claimed by the observation adapter."""
    def __init__(self):self.stop=threading.Event()
    def run(self):self.stop.wait()
    def close(self):self.stop.set()


class Observer:
    def __init__(self,events):self.events=events
    def collect(self,rules):
        state=query()
        return dict(started_at=time.monotonic(),route=state['route'],phase=state['phase'],
                    generation=str(pid()),route_roles=dict(integrated='intel',discrete='nvidia'),
                    gpu_labels=dict(intel='Intel',nvidia='NVIDIA'),inhibitors=[LIMITATION],
                    demands=[],unknown_workload=True,applications=[],available_apps=[],media_details=[],
                    gpu_telemetry='unknown',ac=None)


def reject_execution(*args,**kwargs):
    raise RuntimeError(LIMITATION)


def manual_switch(target,log):
    from runtime import installation_problem
    problem=installation_problem()
    if problem:raise RuntimeError(problem)
    from adapters.kwin_manual import switch
    return switch(target,log)
executor=SimpleNamespace(identity=identity,validate_reports=reject_execution,
                         desktop_ready=lambda *args,**kwargs:False,execute=reject_execution)
