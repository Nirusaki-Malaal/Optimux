#!/usr/bin/python3
"""Passive /proc main-thread wait sampling during the overview workload."""
import collections
import json
import os
from pathlib import Path
import subprocess
import threading
import time

BASE=Path(__file__).resolve().parent
ROOT=BASE.parent.parent
p=subprocess.run(['/opt/optimus-manual/bin/niri','msg','--json','rendering-info'],capture_output=True,text=True,check=True)
# Socket name is emitted by niri as niri.wayland-N.PID.sock.
pid=int(Path(os.environ['NIRI_SOCKET']).name.split('.')[-2])
proc=Path('/proc')/str(pid)
counts=collections.Counter();stacks=collections.Counter();stopped=threading.Event()
fd_names={}
for fd in (proc/'fd').iterdir():
    try:
        name=str(fd.readlink())
        if name.startswith('/dev/dri/') or name.startswith('/dev/nvidia'):fd_names[fd.name]=name
    except OSError:pass

def sample():
    while not stopped.is_set():
        try:
            wait=(proc/'wchan').read_text().strip()
            syscall=(proc/'syscall').read_text().split()
            label=wait
            if syscall and syscall[0]=='16' and len(syscall)>2:
                label+=' ioctl:'+fd_names.get(str(int(syscall[1],16)), 'other-fd')+':'+syscall[2]
            counts[label]+=1
            if wait not in ('0','do_epoll_wait'):
                try:stacks[(proc/'stack').read_text()]+=1
                except OSError:pass
        except OSError as e:counts['read-error:'+type(e).__name__]+=1
        stopped.wait(.01)
start=time.time();before=(proc/'stat').read_text();thread=threading.Thread(target=sample);thread.start()
try:
    workload=subprocess.run(['python3',str(BASE/'benchmark-overview.py')],capture_output=True,text=True,check=True)
finally:stopped.set();thread.join()
result={'pid':pid,'start_unix':start,'end_unix':time.time(),'wait_samples':dict(counts),
    'stacks':[{'stack':k,'samples':v} for k,v in stacks.most_common(12)],
    'before_proc_stat':before,'after_proc_stat':(proc/'stat').read_text(),
    'workload':json.loads(workload.stdout),'hardware_switch_triggered':False,
    'limits':'sampled wait prevalence, not an exact wall-time attribution; no ptrace or clock changes'}
path=ROOT/'validation'/('overview-waits-'+str(time.time_ns())+'.json')
with path.open('x') as f:json.dump(result,f,indent=2)
print(json.dumps({'report':str(path),'wait_samples':dict(counts)}))
