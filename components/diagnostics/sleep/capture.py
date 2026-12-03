#!/usr/bin/env python3
"""Preserve blocked-task evidence while suspend is stalled before the freezer."""
import argparse
import array
import fcntl
import json
import os
from pathlib import Path
import subprocess
import struct
import time


def console_state():
    """Read VT ownership without switching consoles or opening a GPU."""
    result = {}
    for name, path in {
        'active': '/sys/class/tty/tty0/active',
        'nvidia_saved_vt': '/run/nvidia-sleep/Xorg.vt_number',
        'mem_sleep': '/sys/power/mem_sleep',
        'pm_test': '/sys/power/pm_test',
    }.items():
        try:
            result[name] = Path(path).read_text().strip()
        except OSError as error:
            result[name] = {'error': str(error)}
    for name in ('tty0', result.get('active'), 'tty63'):
        if not isinstance(name, str) or not name.startswith('tty') or not name[3:].isdecimal():
            continue
        values = {}
        try:
            fd = os.open('/dev/' + name, os.O_RDONLY | os.O_NOCTTY | os.O_NONBLOCK)
            try:
                mode = bytearray(8)
                fcntl.ioctl(fd, 0x5601, mode)  # VT_GETMODE
                vt_mode, waitv, release, acquire, _ = struct.unpack('@BBhhh', mode)
                values.update(vt_mode=vt_mode, waitv=waitv,
                              release_signal=release, acquire_signal=acquire)
                kd_mode = array.array('i', [0])
                fcntl.ioctl(fd, 0x4B3B, kd_mode)  # KDGETMODE
                values['kd_mode'] = kd_mode[0]
            finally:
                os.close(fd)
        except OSError as error:
            values['error'] = str(error)
        result[name] = values
    return result


def write_record(target, value):
    with target.open('w') as stream:
        json.dump(value, stream, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())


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
                signals = {line.split(':', 1)[0]: line.split(':', 1)[1].strip()
                           for line in status.splitlines()
                           if line.startswith(('SigPnd:', 'ShdPnd:', 'SigBlk:'))}
                rows.append(dict(pid=process.name,tid=task.name,signals=signals,
                                 name=(task/'comm').read_text().strip(),state=state,
                                 wchan=(task/'wchan').read_text().strip(),stack=stack))
            except (OSError,StopIteration):
                continue
    return rows


def snapshot(directory,label):
    value=dict(label=label,wall_time=time.time(),monotonic=time.monotonic(),console=console_state())
    # Persist console state even if the freezer interrupts the slower task scan.
    write_record(directory/(label+'-console.json'), value)
    value['tasks'] = task_stacks()
    value['completed_monotonic'] = time.monotonic()
    target=directory/(label+'.json')
    write_record(target, value)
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
    start=time.monotonic()
    snapshot(directory,'entry')
    if args.once:
        return
    for threshold in (0.25,1,3,15,30,60,120,240):
        while time.monotonic()-start<threshold:
            time.sleep(max(0,min(1,threshold-(time.monotonic()-start))))
        snapshot(directory,'stalled-'+str(threshold)+'s')


if __name__=='__main__':
    main()
