#!/usr/bin/env python3
"""Read active NVIDIA clients using the matching test runtime. Never probe a suspended GPU."""
import ctypes
import json
import os
from pathlib import Path
import sys
import time
from runtime import NVML_BINDINGS,MANUAL


def sample():
    devices=[]
    for card in Path('/sys/class/drm').iterdir():
        if not card.name.startswith('card') or not card.name[4:].isdigit():continue
        try:
            if (card/'device/vendor').read_text().strip()=='0x10de':devices.append((card/'device').resolve())
        except OSError:continue
    if len(devices)!=1:return dict(state='unknown',reason='Need one verified NVIDIA GPU',processes={})
    if (devices[0]/'power/runtime_status').read_text().strip()!='active':
        return dict(state='sleeping',reason='Skipped NVML while GPU is not active',processes={})
    sys.path.insert(0,str(NVML_BINDINGS))
    import pynvml as nv
    version=Path('/sys/module/nvidia/version').read_text().strip()
    library=MANUAL/'package-root/usr/lib'/('libnvidia-ml.so.'+version)
    if not library.is_file():return dict(state='unknown',reason='Matching NVML runtime unavailable',processes={})
    nv.nvmlLib=ctypes.CDLL(str(library))
    initialized=False
    try:
        nv.nvmlInit();initialized=True
        gpu=nv.nvmlDeviceGetHandleByPciBusId(devices[0].name.encode())
        graphics={p.pid for p in nv.nvmlDeviceGetGraphicsRunningProcesses(gpu)}
        utilization={}
        try:
            for p in nv.nvmlDeviceGetProcessUtilization(gpu,0):
                # NVML reports CPU epoch timestamps in microseconds.
                if int(p.timeStamp)>=int((time.time()-5)*1000000):
                    prior=utilization.get(p.pid)
                    if prior is None or int(p.timeStamp)>int(prior.timeStamp):utilization[p.pid]=p
        except nv.NVMLError:pass
        result={}
        for pid in graphics|utilization.keys():
            proc=Path('/proc')/str(pid)
            try:
                if proc.stat().st_uid!=os.getuid():continue
                fields=(proc/'stat').read_text().rsplit(')',1)[1].split()
                if fields[0]=='Z':continue
                u=utilization.get(pid)
                result[str(pid)]=dict(start=fields[19],graphics=pid in graphics,
                    sm_percent=int(u.smUtil) if u is not None else None,
                    decoder_percent=int(u.decUtil) if u is not None else None)
            except (OSError,ValueError,IndexError):continue
        return dict(state='ok',processes=result,observed_at=time.monotonic())
    finally:
        if initialized:nv.nvmlShutdown()

if __name__=='__main__':
    try:print(json.dumps(sample()))
    except Exception as error:print(json.dumps(dict(state='unknown',reason=str(error),processes={})))
