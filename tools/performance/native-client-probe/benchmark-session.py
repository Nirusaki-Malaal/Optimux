#!/usr/bin/env python3
"""Measure the current verified session; never change the GPU route."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import struct
import subprocess
import time

BASE=Path(__file__).resolve().parent
ANSI=re.compile(r'\x1b\[[0-9;]*[A-Za-z]')
FIELDS=re.compile(r'\b([a-z_][a-z_0-9]*)=([0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?)')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--transitions',type=int,default=32)
    parser.add_argument('--dwell',type=float,default=.3)
    args=parser.parse_args()
    if not 4<=args.transitions<=120 or not .15<=args.dwell<=2:parser.error('Invalid workload bounds')
    runtime=Path(os.environ.get('OPTIMUS_MANUAL_RUNTIME','/opt/optimus-manual'))
    binary=runtime/'bin/niri'
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as connection:
        connection.connect(os.environ['NIRI_SOCKET'])
        pid,uid,_=struct.unpack('3i',connection.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
    if uid!=os.getuid():raise RuntimeError('Foreign compositor')
    with Path(f'/proc/{pid}/exe').open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
    manifest=json.loads((runtime/'manifest.json').read_text())
    if digest!=manifest['niri_sha256']:raise RuntimeError('Running compositor does not match runtime')
    def query(*items):
        result=subprocess.run([str(binary),'msg','--json',*items],capture_output=True,text=True,timeout=5,check=True)
        if items[0]=='action' and not result.stdout.strip():return None
        return json.loads(result.stdout)
    before=query('panel-switch-status');render=query('rendering-info');outputs=query('outputs')
    if before['phase']!='idle' or before.get('error'):raise RuntimeError('Panel is not settled')
    initial=query('overview-state')['is_open']
    windows_before={item['id'] for item in query('windows')}
    logpath=Path(f'/proc/{pid}/fd/2').resolve(strict=True)
    if not logpath.is_file():raise RuntimeError('Compositor timing log is not a regular file')
    refresh=[]
    for card in sorted(Path('/dev/dri').glob('card[0-9]*')):
        result=subprocess.run([str(BASE/'drm-refresh'),str(card)],capture_output=True,text=True,timeout=7)
        refresh.extend(dict(device=str(card),**json.loads(line)) for line in result.stdout.splitlines() if line.startswith('{'))
    result=dict(kernel=os.uname().release,boot_id=Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
                compositor_pid=pid,compositor_sha256=digest,route_before=before,rendering=render,outputs=outputs,
                hardware_refresh_samples=refresh,hardware_switch_triggered=False,transitions=[],
                limits=['Compositor CPU render-submit stages are not GPU timer-query execution time.',
                        'Completion FPS includes idle gaps and is not maximum animation FPS.',
                        'Reported timing percentiles are per-window; their worst value is not a pooled global percentile.',
                        'Presentation/callback timing is not physical input-to-photon latency.'])
    with logpath.open('rb') as log:
        try:
            for index in range(4):
                opened=not initial if index%2==0 else initial
                query('action','open-overview' if opened else 'close-overview');time.sleep(.35)
            time.sleep(2.2)
            log.seek(0,2);result['start_unix']=time.time()
            for index in range(args.transitions):
                opened=not initial if index%2==0 else initial
                started=time.monotonic_ns()
                query('action','open-overview' if opened else 'close-overview')
                actual=query('overview-state')['is_open']
                result['transitions'].append(dict(requested_open=opened,observed_open=actual,
                    ipc_roundtrip_ms=(time.monotonic_ns()-started)/1e6))
                if actual!=opened:raise RuntimeError('Overview changed unexpectedly')
                time.sleep(args.dwell)
        finally:
            query('action','open-overview' if initial else 'close-overview')
            result['end_unix']=time.time()
        # A final presentation lets a completed two-second sample reach the log.
        time.sleep(.25)
        lines=log.read().decode('utf-8',errors='replace').splitlines()
    samples=[]
    for line in lines:
        plain=ANSI.sub('',line)
        if 'optimus-frame-timing' not in plain:continue
        fields={key:float(value) for key,value in FIELDS.findall(plain)}
        stamp=re.match(r'(\d{4}-\d\d-\d\dT[^ ]+)',plain)
        if not stamp:continue
        from datetime import datetime
        end=datetime.fromisoformat(stamp.group(1).replace('Z','+00:00')).timestamp()
        if end-fields.get('sample_seconds',float('inf'))<result['start_unix']:continue
        if end>result['end_unix']:continue
        samples.append(fields)
    result['samples']=samples
    result['route_after']=query('panel-switch-status')
    result['windows_retained']=windows_before.issubset({item['id'] for item in query('windows')})
    result['overview_restored']=query('overview-state')['is_open']==initial
    result['valid']=result['route_after']==before and result['windows_retained'] and result['overview_restored'] and bool(samples)
    keys=['animation_interval_p95_ms','render_submit_p95_ms','composition_p95_ms','drm_callback_delay_p95_ms','queue_p95_ms']
    summary={key+'_worst_window':max((item[key] for item in samples if key in item),default=None) for key in keys}
    for key in ['animation_interval_samples','animation_skipped_vblanks','completed_frames','cpu_transfer_attempts','gpu_shadow_copies','late_flips']:
        summary[key]=sum(item.get(key,0) for item in samples)
    denominator=summary['animation_interval_samples']+summary['animation_skipped_vblanks']
    summary['animation_skipped_refresh_percent']=100*summary['animation_skipped_vblanks']/denominator if denominator else None
    result['summary']=summary
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(dict(report=str(args.output),valid=result['valid'],route=before['route'],sample_windows=len(samples),summary=summary)))
    if not result['valid']:raise SystemExit(1)


if __name__=='__main__':main()
