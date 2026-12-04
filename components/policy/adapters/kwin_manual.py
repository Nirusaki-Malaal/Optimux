"""Serialized KWin manual handoff actor. Software adoption is not visibility proof."""
import fcntl
import json
import os
from pathlib import Path
import time


def lock_path():
    return Path(os.environ.get('XDG_RUNTIME_DIR',f'/run/user/{os.getuid()}'))/'optimux-kwin-switch.lock'


def busy():
    with lock_path().open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return True
        fcntl.flock(lock,fcntl.LOCK_UN)
    return False


def display_mask():
    from platform_profiles import load_profile,matches_dmi
    path=os.environ.get('OPTIMUX_PLATFORM_PROFILE')
    if not path:raise RuntimeError('No reviewed platform profile is selected')
    profile=load_profile(path)
    if not matches_dmi(profile):raise RuntimeError('The installed platform does not match this machine')
    mask=profile.get('panel_display_mask')
    if type(mask) is not int or not 0<mask<=0xffffffff or mask&(mask-1):
        raise RuntimeError('The platform has no reviewed NVIDIA panel display mask')
    return mask


def call(method,*args):
    from adapters import kwin
    return json.loads(kwin.bus('org.kde.KWin','/org/optimux/Handoff','org.optimux.Handoff1.'+method,*args))


def pump(target,owner,stream,timeout=45):
    from adapters import kwin
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        if kwin.identity()!=owner:raise RuntimeError('KWin changed during handoff')
        state=kwin.query()
        if state.get('confirmation_required'):
            # ACK_ADOPTED settles kernel ownership; it never asserts physical visibility.
            state=call('adopted',state['pending_transaction'],state['pending_operation'])
            if state.get('error'):raise RuntimeError(state['error'])
        if not state.get('busy'):
            if state.get('route')==target and state.get('native') and state.get('phase')=='idle' and not state.get('error'):
                return state
            raise RuntimeError(state.get('error') or 'KWin did not settle on the requested native route')
        time.sleep(.05)
    raise RuntimeError('KWin handoff timed out; recovery is required')


def restore(source,owner,stream):
    from adapters import kwin
    if kwin.identity()!=owner:return False
    state=kwin.query()
    if state.get('confirmation_required'):
        call('confirm',state['pending_transaction'],state['pending_operation'],'false')
        state=pump(source,owner,stream,15)
    elif state.get('busy'):
        call('recover')
        state=pump(source,owner,stream,15)
    if state.get('route')==source and state.get('native') and state.get('phase') in ('idle','unbound'):
        return True
    if not state.get('busy'):
        call('switchGpu',source,display_mask())
        pump(source,owner,stream,30)
        return True
    return False


def switch(target,log):
    from adapters import kwin
    if target not in ('intel','nvidia'):raise ValueError('Invalid target GPU')
    mask=display_mask()
    with lock_path().open('a') as lock,Path(log).open('a',buffering=1) as stream:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise RuntimeError('A KWin switch is already running')
        owner=kwin.identity();state=kwin.query();source=state.get('route')
        if state.get('manual_api')!=2 or not state.get('experimental_enabled') or state.get('busy') or state.get('controller_ready') is not True or state.get('session_active') is not True or state.get('native') is not True or state.get('phase') not in ('idle','unbound') or source not in ('intel','nvidia'):
            raise RuntimeError('KWin manual handoff is unavailable in this session')
        if source==target:return 0
        before=kwin.display_status()
        try:
            if not state.get('bound'):
                stream.write('Checking both GPU snapshot paths without changing the MUX.\n')
                probe=call('probeRoundtrip')
                if not (probe.get('admission_ready') and probe.get('roundtrip_completed') and probe.get('snapshots_clearable')):raise RuntimeError(probe.get('preflight_error') or 'GPU snapshot probe failed')
            if kwin.identity()!=owner:raise RuntimeError('KWin changed before submission')
            stream.write(f'Switching {source} → {target} using GPU snapshots.\n')
            result=call('switchGpu',target,mask)
            if result.get('error'):raise RuntimeError(result['error'])
            pump(target,owner,stream)
            after=kwin.display_status()
            if any(before[key]!=after[key] for key in ('refresh','scale','resolution')):
                raise RuntimeError('Display mode or scaling changed during handoff')
            stream.write('Native rendering resumed. Physical image and input remain unverified.\n')
            return 0
        except Exception as error:
            stream.write(f'Switch failed: {error}\n')
            try:recovered=restore(source,owner,stream)
            except Exception as recovery_error:
                stream.write(f'Recovery failed: {recovery_error}\n');recovered=False
            stream.write('Original native route restored in software.\n' if recovered else 'Recovery incomplete; retained resources must remain held.\n')
            return 1
