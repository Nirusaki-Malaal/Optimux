#!/usr/bin/env python3
"""Summarize presentation-time feedback from composed-window probe captures."""
import argparse
import json
import math
from pathlib import Path
import statistics


def percentile(values,fraction):
    return sorted(values)[max(0,math.ceil(len(values)*fraction)-1)]


def analyze(paths,warmup_seconds=2):
    intervals=[];latencies=[];frames=0;seconds=0;refreshes=[];renderers=set();flags=set();discarded=0;runs=[]
    for path in paths:
        rows=[json.loads(line) for line in Path(path).read_text().splitlines()]
        renderers.update(row['renderer'] for row in rows if row['event']=='renderer')
        clock=next(row['clock_id'] for row in rows if row['event']=='clock')
        samples=[row for row in rows if row['event']=='presented']
        first=samples[0]['presented_ns']+warmup_seconds*1e9
        samples=[row for row in samples if row['presented_ns']>=first]
        if len(samples)<300:raise ValueError('Insufficient stable presentation samples: '+str(path))
        dt=[(b['presented_ns']-a['presented_ns'])/1e6 for a,b in zip(samples,samples[1:])]
        elapsed=(samples[-1]['presented_ns']-samples[0]['presented_ns'])/1e9
        if elapsed<5:raise ValueError('Stable sample is shorter than five seconds: '+str(path))
        intervals+=dt;seconds+=elapsed;frames+=len(samples)
        refreshes += [row['refresh_ns']/1e6 for row in samples]
        flags.update(row['flags'] for row in samples)
        if clock==1:latencies += [(row['presented_ns']-row['submitted_ns'])/1e6 for row in samples]
        discarded+=sum(row['event']=='discarded' for row in rows)
        runs.append(dict(path=str(path),frames=len(samples),seconds=elapsed,presented_fps=(len(samples)-1)/elapsed))
    refresh=statistics.median(refreshes)
    return dict(renderer=sorted(renderers),runs=runs,analyzed_frames=frames,analyzed_seconds=seconds,
        presented_fps=len(intervals)/seconds,reported_refresh_ms=refresh,
        interval_p50_ms=percentile(intervals,.5),interval_p95_ms=percentile(intervals,.95),interval_p99_ms=percentile(intervals,.99),
        max_interval_ms=max(intervals),intervals_over_1_5_refresh_pct=100*sum(dt>refresh*1.5 for dt in intervals)/len(intervals),
        submit_to_present_p50_ms=percentile(latencies,.5) if latencies else None,
        submit_to_present_p95_ms=percentile(latencies,.95) if latencies else None,
        discarded_total=discarded,presentation_flags=sorted(flags),
        limits='Animated composed window, client frame callbacks and compositor included; no input-latency, pixel-fidelity or native-boot baseline claim.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('captures',nargs='+',type=Path)
    parser.add_argument('--warmup',type=float,default=2)
    args=parser.parse_args();print(json.dumps(analyze(args.captures,args.warmup),indent=2))


if __name__=='__main__':main()
