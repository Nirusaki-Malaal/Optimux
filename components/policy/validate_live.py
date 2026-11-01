#!/usr/bin/env python3
"""Authorized real Auto cycle using synthetic 4K playback, never mock actuation.

Requires prior operator-verified commissioning. Leaves Auto selected on success;
pauses Auto on failure. Only closes the exact player process launched here.
"""
import json
import argparse
import os
from pathlib import Path
import subprocess
import time
import executor
import service

BASE=Path(__file__).resolve().parent
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--output-dir',type=Path,default=BASE.parent/'validation')
parser.add_argument('--renderer',choices=('nvidia','intel'),default='nvidia')
parser.add_argument('--no-metadata',action='store_true',help='Exercise general hardware-media detection without mpv dimensions')
opts=parser.parse_args()
OUT=opts.output_dir.resolve();OUT.mkdir(parents=True,exist_ok=True)
assert os.getuid()!=0,'Run as desktop user'
before=executor.identity()
status=service.client({'command':'status'})
assert status.get('execution_enabled') and not status.get('busy') and status.get('current_route')=='intel',status
outputs=executor.query('outputs')
panels=[o for o in outputs.values() if o.get('logical') is not None and o['name'].startswith('eDP-')]
assert len(panels)==1
panel=panels[0];mode=panel['modes'][panel['current_mode']]
settings=[mode['width'],mode['height'],mode['refresh_rate'],panel['logical']['scale']]
nv=opts.renderer=='nvidia'
env=dict(os.environ,LD_LIBRARY_PATH='/opt/optimus-manual/package-root/usr/lib',
         DRI_PRIME='pci-0000_01_00_0' if nv else 'pci-0000_00_02_0',__NV_PRIME_RENDER_OFFLOAD='1' if nv else '0',
         __GLX_VENDOR_LIBRARY_NAME='nvidia' if nv else 'mesa',__VK_LAYER_NV_optimus='NVIDIA_only' if nv else 'non_NVIDIA_only')
if not nv:env['LIBVA_DRIVER_NAME']='iHD'
args=['mpv','--no-config','--no-audio','--vo=gpu-next','--gpu-api='+('vulkan' if nv else 'opengl'),'--gpu-context='+('waylandvk' if nv else 'wayland'),
      '--hwdec='+('nvdec' if nv else 'vaapi'),'--geometry=960x540','--loop-file=inf','--title=Optimus Auto 4K cycle test',
      *(['--script='+str(BASE/'mpv-telemetry.lua')] if not opts.no_metadata else []),'--log-file='+str(OUT/'policy-live-mpv.log'),
      '/home/nirusaki/.cache/optimus-research/media-test/4k-policy-test.mp4']
report=dict(kind='real commissioned automatic 4K-triggered physical panel cycle',identity_before=before,
            settings=settings,renderer=opts.renderer,metadata_enabled=not opts.no_metadata,started=time.time(),events=[],success=False)
player=None;started=time.monotonic()
def event(stage,**kw):
    value=dict(stage=stage,elapsed_seconds=round(time.monotonic()-started,3),**kw)
    report['events'].append(value);print(json.dumps(value),flush=True)
def stop_player():
    if player is not None and player.poll() is None:
        player.terminate()
        try:player.wait(timeout=5)
        except subprocess.TimeoutExpired:player.kill();player.wait()
try:
    service.client({'command':'mode','mode':'auto'})
    with (OUT/'policy-live-mpv-console.log').open('w') as console:
        player=subprocess.Popen(args,env=env,stdout=console,stderr=console)
    event('workload_started',pid=player.pid)
    phase='promote';last=None;deadline=started+200
    while time.monotonic()<deadline:
        s=service.client({'command':'status'})
        compact={k:s.get(k) for k in ('mode','rollout','state','reason','current_route','desired_route','busy','countdown_seconds','blockers')}
        if compact!=last:event('observation',**compact);last=compact
        if s.get('mode')!='auto':raise RuntimeError('Auto paused externally or by recovery')
        if not s.get('execution_enabled'):raise RuntimeError('Execution gate closed after a failed/interrupted operation')
        if s.get('state') in ('latched','failed'):raise RuntimeError('Automatic controller reported failure')
        if phase=='promote' and s.get('current_route')=='nvidia' and not s.get('busy'):
            assert executor.desktop_ready('nvidia',settings),'NVIDIA native shell/readiness check failed'
            report['nvidia_status']=executor.query('panel-switch-status')
            report['nvidia_rendering']=executor.query('rendering-info')
            event('nvidia_ready',**report['nvidia_status'])
            stop_player();event('workload_stopped');phase='demote'
        elif phase=='demote' and s.get('current_route')=='intel' and not s.get('busy'):
            assert executor.desktop_ready('intel',settings),'Intel native shell/readiness check failed'
            report['intel_status']=executor.query('panel-switch-status')
            report['intel_rendering']=executor.query('rendering-info')
            event('intel_ready',**report['intel_status'])
            report['identity_after']=executor.identity()
            assert before==report['identity_after'],'Compositor identity changed'
            report['success']=True;break
        if phase=='promote' and player.poll() is not None:raise RuntimeError('Test player exited before promotion')
        time.sleep(1)
    if not report['success']:raise TimeoutError('Auto cycle did not complete within 200 seconds')
except Exception as error:
    report['error']=str(error)
    service.client({'command':'mode','mode':'manual'})
    raise
finally:
    stop_player();report['finished']=time.time()
    (OUT/'policy-live-cycle.json').write_text(json.dumps(report,indent=2)+'\n')
