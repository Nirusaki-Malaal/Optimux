#!/usr/bin/env python3
"""Actual user-selected Wine game Auto test, using a separate test prefix.

No Steam identity is synthesized. The game's actual compositor application ID
is enrolled as a persistent application rule only after observing its window.
Only that prefix and that exact game window are closed by this test.
"""
import json
import argparse
import os
from pathlib import Path
import subprocess
import time
import executor
import service
from x11 import X11Resolver

BASE=Path(__file__).resolve().parent
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--output-dir',type=Path,default=BASE.parent/'validation/auto-farmington-game')
parser.add_argument('--attach',action='store_true',help='Observe the already running game in the same isolated test prefix')
args=parser.parse_args()
OUT=args.output_dir.resolve()
OUT.mkdir(parents=True,exist_ok=True)
PREFIX=Path.home()/'.cache/optimus-farmington-test'
GAME=Path('/mnt/files/Farmington Tales/wrapgame.exe')
assert os.getuid()!=0,'Run as desktop user'
before=executor.identity();initial=service.client({'command':'status'})
assert initial.get('current_route')=='intel' and initial.get('execution_enabled') and not initial.get('busy'),initial
assert not OUT.joinpath('report.json').exists(),'Keep prior test evidence; choose a fresh output directory'
outputs=executor.query('outputs')
panel=next(o for o in outputs.values() if o.get('logical') is not None and o['name'].startswith('eDP-'))
mode=panel['modes'][panel['current_mode']]
settings=[mode['width'],mode['height'],mode['refresh_rate'],panel['logical']['scale']]
env=dict(os.environ,WINEPREFIX=str(PREFIX),WINEARCH='win64',DISPLAY=':0',
         WINEDLLOVERRIDES='mscoree,mshtml,winemenubuilder.exe=d',
         LD_LIBRARY_PATH='/opt/optimus-manual/package-root/usr/lib',DRI_PRIME='pci-0000_01_00_0',
         __NV_PRIME_RENDER_OFFLOAD='1',__GLX_VENDOR_LIBRARY_NAME='nvidia',__VK_LAYER_NV_optimus='NVIDIA_only')
PREFIX.parent.mkdir(parents=True,exist_ok=True)
started=time.monotonic();game_window=None;player=None
resolver=X11Resolver(service.process_info)
report=dict(kind='real Farmington Tales Wine game with actual application profile',
            game=str(GAME),prefix=str(PREFIX),identity_before=before,settings=settings,started=time.time(),events=[],success=False)
def event(stage,**kw):
    value=dict(stage=stage,elapsed_seconds=round(time.monotonic()-started,3),**kw)
    report['events'].append(value);print(json.dumps(value),flush=True)
def own_process(pid):
    try:
        values=dict(s.split(b'=',1) for s in Path(f'/proc/{pid}/environ').read_bytes().split(b'\0') if b'=' in s)
        return values.get(b'WINEPREFIX')==os.fsencode(PREFIX)
    except OSError:return False
def close_window():
    if game_window is not None:
        windows=resolver.resolve(executor.query('windows'))
        if any(w['id']==game_window['id'] and own_process(w.get('pid')) for w in windows):
            subprocess.run([executor.NIRI,'msg','action','close-window','--id',str(game_window['id'])],check=True,timeout=3)
try:
    if not args.attach:
        with (OUT/'wine.log').open('w') as log:
            player=subprocess.Popen(['/usr/bin/wine',str(GAME)],cwd=GAME.parent,env=env,stdout=log,stderr=log)
    event('existing_game_attached' if args.attach else 'game_launched',launcher_pid=player.pid if player else None)
    phase='window';last=None;hold_until=None;deadline=started+300
    while time.monotonic()<deadline:
        windows=resolver.resolve(executor.query('windows'))
        if phase=='window':
            for window in windows:
                app=window.get('app_id') or ''
                if 'wrapgame' in app.lower() and own_process(window.get('pid')):
                    game_window=window
                    service.client({'command':'rule','app_id':app})
                    subprocess.run([executor.NIRI,'msg','action','focus-window','--id',str(window['id'])],check=True,timeout=3)
                    event('actual_game_profile_added',app_id=app,pid=window['pid'],window_id=window['id'])
                    phase='promote';break
        s=service.client({'command':'status'})
        compact={k:s.get(k) for k in ('mode','rollout','state','reason','current_route','desired_route','busy','countdown_seconds','applications')}
        if compact!=last:event('observation',**compact);last=compact
        if s.get('mode')!='auto' or not s.get('execution_enabled'):raise RuntimeError('Auto was paused or its execution gate closed')
        if phase=='promote' and s.get('current_route')=='nvidia' and not s.get('busy'):
            assert executor.desktop_ready('nvidia',settings)
            report['nvidia_status']=executor.query('panel-switch-status');report['nvidia_rendering']=executor.query('rendering-info')
            event('nvidia_game_ready',**report['nvidia_status']);phase='hold';hold_until=time.monotonic()+30
        elif phase=='hold' and time.monotonic()>=hold_until:
            close_window();event('game_close_requested');phase='exit';hold_until=time.monotonic()+10
        elif phase=='exit':
            alive=any(w['id']==game_window['id'] for w in windows)
            if not alive:
                # Stops Wine's background services only in this isolated prefix.
                subprocess.run(['/usr/bin/wineserver','-k'],env=env,timeout=5,check=True)
                event('game_exited');phase='demote'
            elif time.monotonic()>hold_until:raise RuntimeError('Game did not close gracefully; leaving it for the operator')
        elif phase=='demote' and s.get('current_route')=='intel' and not s.get('busy'):
            assert executor.desktop_ready('intel',settings)
            assert executor.identity()==before
            report['intel_status']=executor.query('panel-switch-status');report['intel_rendering']=executor.query('rendering-info')
            report['identity_after']=executor.identity()
            event('intel_ready',**report['intel_status']);report['success']=True;break
        if phase=='window' and time.monotonic()-started>90:raise RuntimeError('No actual Farmington game window appeared within 90 seconds')
        if phase=='window' and player is not None and player.poll() is not None:raise RuntimeError('Wine exited before creating the game window; inspect wine.log')
        time.sleep(1)
    if not report['success']:raise TimeoutError('Game cycle did not finish within 300 seconds')
except Exception as error:
    report['error']=str(error)
    service.client({'command':'mode','mode':'manual'})
    raise
finally:
    report['finished']=time.time()
    (OUT/'report.json').write_text(json.dumps(report,indent=2)+'\n')
