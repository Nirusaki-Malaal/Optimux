#!/usr/bin/env python3
"""Trace cold/warm overview delivery using a private tracefs instance. Never switch GPUs."""
import argparse
import json
import os
from pathlib import Path
import runpy
import subprocess
import time

BASE = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--idle', type=float, default=20)
args = parser.parse_args()
if not 5 <= args.idle <= 60:
    parser.error('idle must be 5..60 seconds')
m = runpy.run_path(str(BASE / 'benchmark-overview.py'))
request = m['request']
identity = m['compositor_identity']()
initial = request('overview-state')['is_open']
route = request('panel-switch-status')
if route['phase'] not in ('idle', 'unbound'):
    raise SystemExit('Unsettled handoff; refusing workload')
trace = Path('/sys/kernel/tracing/instances') / ('optimus-idle-' + str(os.getpid()))
trace.mkdir()
result = dict(compositor=identity, idle_seconds=args.idle, route_before=route,
              rendering=request('rendering-info'), hardware_switch_triggered=False,
              optical_latency_measured=False, observations=[])
try:
    (trace/'trace_clock').write_text('mono')
    for event in ('drm_vblank_event_queued', 'drm_vblank_event_delivered'):
        (trace/'events/drm'/event/'enable').write_text('1')
    (trace/'tracing_on').write_text('1')
    request('action', 'close-overview')
    for label, idle in [('cold', args.idle), ('warm', .5)]:
        time.sleep(idle)
        marker = time.monotonic()
        (trace/'trace_marker').write_text(label+'-open')
        request('action', 'open-overview')
        result['observations'].append(dict(label=label, command_start_monotonic=marker,
                                           command_return_monotonic=time.monotonic()))
        time.sleep(1)
        request('action', 'close-overview')
finally:
    (trace/'tracing_on').write_text('0')
    raw = (trace/'trace').read_text()
    for event in ('drm_vblank_event_queued', 'drm_vblank_event_delivered'):
        (trace/'events/drm'/event/'enable').write_text('0')
    trace.rmdir()
    request('action', 'open-overview' if initial else 'close-overview')
result['route_after'] = request('panel-switch-status')
result['workload_valid'] = route == result['route_after']
path = BASE.parent.parent/'validation'/('idle-overview-'+str(time.time_ns()))
path.with_suffix('.trace').write_text(raw)
path.with_suffix('.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(dict(report=str(path.with_suffix('.json')), trace=str(path.with_suffix('.trace')),
                      workload_valid=result['workload_valid'])))
