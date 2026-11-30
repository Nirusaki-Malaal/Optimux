#!/usr/bin/python3
"""Brief overview transition workload; restore view state and never switch GPUs."""
import json
import hashlib
import argparse
import os
from pathlib import Path
import socket
import struct
import subprocess
import time

BASE=Path(__file__).resolve().parent
ROOT=BASE.parent.parent
BINARY='/opt/optimus-manual/bin/niri'

def compositor_identity(allow_running_build=False):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(3)
        connection.connect(os.environ['NIRI_SOCKET'])
        pid, uid, _ = struct.unpack('3i', connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    def digest(path):
        with Path(path).open('rb') as stream:
            return hashlib.file_digest(stream, 'sha256').hexdigest()
    actual = digest(f'/proc/{pid}/exe')
    installed = digest(BINARY)
    if actual != installed and not allow_running_build:
        raise SystemExit('The running compositor is an older build. Log out and log in before benchmarking the installed performance fix.')
    manifest = json.loads(Path('/opt/optimus-manual/manifest.json').read_text())
    if installed != manifest['niri_sha256']:
        raise SystemExit('Installed compositor and manifest do not match')
    running_manifest = manifest if actual == installed else {}
    if actual != installed:
        for backup in (ROOT/'boot-test/manual-stack/revisions').glob('*/old-manifest-*.json'):
            record = json.loads(backup.read_text())
            if record.get('niri_sha256') == actual:
                running_manifest = record
                break
    return {'pid': pid, 'uid': uid, 'sha256': actual,
            'installed_sha256': installed,
            'running_matches_installed': actual == installed,
            'compositor_revision': running_manifest.get('compositor_revision', 'unrecorded'),
            'build_profile': running_manifest.get('build_profile', 'unrecorded'),
            'boot_id': Path('/proc/sys/kernel/random/boot_id').read_text().strip()}

def request(*args):
    p=subprocess.run([BINARY,'msg','--json',*args],capture_output=True,text=True,timeout=5,check=True)
    p.check_returncode()
    return json.loads(p.stdout) if p.stdout.strip() else None

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--transitions',type=int,default=16)
    parser.add_argument('--dwell',type=float,default=.45)
    parser.add_argument('--allow-running-build', action='store_true',
                        help='Measure the running build and record its separate identity when a newer build is installed')
    args=parser.parse_args()
    if not 2 <= args.transitions <= 64 or not .05 <= args.dwell <= 2:
        parser.error('transitions must be 2..64; dwell must be .05..2 seconds')
    identity=compositor_identity(args.allow_running_build)
    initial=request('overview-state')['is_open']
    before=request('windows')
    route=request('panel-switch-status')
    if route['phase'] not in ('idle','unbound'):
        raise SystemExit('No overview workload during an unsettled handoff')
    result={'compositor':identity,'initial_overview_open':initial,'route_before':route,'rendering_before':request('rendering-info'),
        'start_unix':time.time(),'hardware_switch_triggered':False,'transitions':[],
        'workload':f'{args.transitions} alternating overview transitions, {args.dwell}s dwell; includes dwell/idle, not maximum FPS',
        'requested_transitions':args.transitions,'dwell_seconds':args.dwell}
    try:
        for index in range(args.transitions):
            opened=not initial if index%2==0 else initial
            request('action','open-overview' if opened else 'close-overview')
            actual=request('overview-state')['is_open']
            result['transitions'].append({'unix':time.time(),'requested_open':opened,'observed_open':actual})
            if actual!=opened: raise RuntimeError('Overview state changed unexpectedly; workload invalid')
            time.sleep(args.dwell)
    finally:
        request('action','open-overview' if initial else 'close-overview')
        result['end_unix']=time.time()
    after=request('windows')
    result['windows_retained']={w['id'] for w in before}.issubset({w['id'] for w in after})
    result['route_after']=request('panel-switch-status')
    p=subprocess.run(['python3',str(BASE/'collect-timings.py')],capture_output=True,text=True,check=True)
    timing=json.loads(p.stdout)['report'];result['timing_report']=timing
    samples=json.loads(Path(timing).read_text())['compositor_samples']
    result['workload_timing_samples']=[r for r in samples if
        result['start_unix'] <= int(r.get('__REALTIME_TIMESTAMP','0'))/1e6
            - r.get('timing_fields',{}).get('sample_seconds',float('inf'))
        and int(r.get('__REALTIME_TIMESTAMP','0'))/1e6 <= result['end_unix']]
    result['workload_valid'] = result['windows_retained'] and result['route_before']==result['route_after']
    path=ROOT/'validation'/('overview-workload-'+str(time.time_ns())+'.json')
    with path.open('x') as f:json.dump(result,f,indent=2)
    print(json.dumps({'report':str(path),'workload_valid':result['workload_valid'],
        'timing_windows':len(result['workload_timing_samples']), 'hardware_switch_triggered':False}))
if __name__=='__main__':main()
