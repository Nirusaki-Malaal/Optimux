#!/usr/bin/env python3
"""Preserve blocked-task evidence while suspend is stalled before the freezer."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import time


def task_stacks(proc=Path('/proc')):
    rows=[]
    for process in proc.iterdir():
        if not process.name.isdecimal():
            continue
        try:
            tasks=list((process/'task').iterdir())
        except OSError:
            continue
        for task in tasks:
            try:
                status=(task/'status').read_text()
                state=next(line for line in status.splitlines() if line.startswith('State:'))
                # Sleeping lock waiters can be interruptible (S) as well as D.
                stack=(task/'stack').read_text()[:16384]
                if not stack.strip():
                    continue
                rows.append(dict(pid=process.name,tid=task.name,
                                 name=(task/'comm').read_text().strip(),state=state,
                                 wchan=(task/'wchan').read_text().strip(),stack=stack))
            except (OSError,StopIteration):
                continue
    return rows


def snapshot(directory,label):
    value=dict(label=label,wall_time=time.time(),monotonic=time.monotonic(),tasks=task_stacks())
    target=directory/(label+'.json')
    target.write_text(json.dumps(value,indent=2)+'\n')
    with target.open('rb') as stream:
        os.fsync(stream.fileno())
    result=subprocess.run(['dmesg','--time-format','iso'],capture_output=True,text=True,timeout=5)
    kernel=directory/(label+'-kernel.log')
    kernel.write_text(result.stdout[-2_000_000:]+result.stderr)
    with kernel.open('rb') as stream:
        os.fsync(stream.fileno())


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=Path('/var/lib/optimux/sleep'))
    parser.add_argument('--once',action='store_true')
    args=parser.parse_args()
    args.root.mkdir(parents=True,exist_ok=True,mode=0o700)
    boot=Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    directory=args.root/(boot+'-'+str(time.time_ns()))
    directory.mkdir(mode=0o700)
    snapshot(directory,'entry')
    if args.once:
        return
    start=time.monotonic()
    for threshold in (15,30,60,120,240):
        while time.monotonic()-start<threshold:
            time.sleep(max(0,min(1,threshold-(time.monotonic()-start))))
        snapshot(directory,'stalled-'+str(threshold)+'s')


if __name__=='__main__':
    main()
