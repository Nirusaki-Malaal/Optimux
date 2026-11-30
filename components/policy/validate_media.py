#!/usr/bin/env python3
"""Actual synthetic 4K playback/detection check. Never actuates the panel MUX."""
import json
import os
from pathlib import Path
import subprocess
import time
from service import process_info,query
from sensors import create_workloads

BASE=Path(__file__).resolve().parent
OUT=BASE.parent/'validation'
assert os.getuid()!=0,'Run as desktop user'
before=query('panel-switch-status')
results=[]
for renderer,hwdec,api,context,metadata in [('nvidia','nvdec','vulkan','waylandvk',True),('intel','vaapi','opengl','wayland',True),('intel','vaapi','opengl','wayland',False)]:
    env=dict(os.environ,LD_LIBRARY_PATH='/opt/optimus-manual/package-root/usr/lib',
             DRI_PRIME='pci-0000_01_00_0' if renderer=='nvidia' else 'pci-0000_00_02_0',
             __NV_PRIME_RENDER_OFFLOAD='1' if renderer=='nvidia' else '0',
             __GLX_VENDOR_LIBRARY_NAME='nvidia' if renderer=='nvidia' else 'mesa',
             __VK_LAYER_NV_optimus='NVIDIA_only' if renderer=='nvidia' else 'non_NVIDIA_only')
    if renderer=='intel':env['LIBVA_DRIVER_NAME']='iHD'
    suffix=renderer if metadata else renderer+'-generic'
    log=OUT/f'policy-4k-{suffix}.log'
    args=['mpv','--no-config','--no-audio','--vo=gpu-next','--gpu-api='+api,'--gpu-context='+context,
          '--hwdec='+hwdec,'--geometry=960x540','--loop-file=inf','--title=Optimus policy 4K validation',
          *(['--script='+str(BASE/'mpv-telemetry.lua')] if metadata else []),'--log-file='+str(log),
          '/home/nirusaki/.cache/optimus-research/media-test/4k-policy-test.mp4']
    with (OUT/f'policy-4k-{suffix}-console.log').open('w') as console:
        p=subprocess.Popen(args,env=env,stdout=console,stderr=console)
        try:
            observer=create_workloads(process_info);samples=[]
            deadline=time.monotonic()+14
            while time.monotonic()<deadline and p.poll() is None:
                windows=query('windows')
                # Limit this validation to our exact process, never other apps.
                windows=[w for w in windows if w.get('pid')==p.pid]
                r=observer.observe(windows)
                samples.append(dict(demands=r['demands'],details=r['details'],telemetry=r['telemetry']))
                category='[4K video]' if metadata else '[hardware media]'
                if any(category in d for d in r['demands']):break
                time.sleep(.5)
            # Allow decoder initialization to complete before inspecting evidence.
            time.sleep(1)
            text=log.read_text()
            hardware=f'Using hardware decoding ({hwdec})' in text
            detected=any(any(category in d for d in s['demands']) for s in samples)
            result=dict(renderer=renderer,pid=p.pid,hardware_decoder=hwdec,hardware_decoding_verified=hardware,metadata_enabled=metadata,
                        workload_detected=detected,samples=samples)
            results.append(result)
        finally:
            if p.poll() is None:p.terminate()
            try:p.wait(timeout=5)
            except subprocess.TimeoutExpired:p.kill();p.wait()
after=query('panel-switch-status')
report=dict(kind='actual synthetic 3840x2160 H264 playback and read-only workload detection',
            hardware_switch_triggered=False,route_unchanged=before==after,results=results)
(OUT/'policy-media-validation.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
assert before==after,'Unexpected panel state change'
assert all(r['hardware_decoding_verified'] and r['workload_detected'] for r in results),report
