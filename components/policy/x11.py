"""Resolve Xwayland proxy PIDs using local server XRes identities, never _NET_WM_PID."""
import copy
import json
import os
from pathlib import Path
import subprocess
import time
from runtime import X11_PROBE

PROBE=X11_PROBE
PROXIES={'xwayland-satellite','Xwayland'}


class X11Resolver:
    def __init__(self,process_info):
        self.info=process_info;self.cache={}

    def resolve(self,windows):
        result=copy.deepcopy(windows);groups={}
        for window in result:
            try:
                proxy=window['pid'];node=self.info(proxy)
                if Path(node['exe']).name not in PROXIES:continue
                window.update(transport_pid=proxy,pid=None,pid_resolution='unknown')
                raw=(Path('/proc')/str(proxy)/'cmdline').read_bytes().split(b'\0')
                displays=[os.fsdecode(a) for a in raw if a.startswith(b':') and a[1:].isdigit()]
                if len(displays)!=1:raise OSError('Xwayland display unavailable')
                groups.setdefault((proxy,node['start'],displays[0]),[]).append(window)
            except (OSError,KeyError,TypeError):continue
        now=time.monotonic()
        for key,items in groups.items():
            cached=self.cache.get(key)
            if cached is None or now-cached[0]>2:
                try:
                    p=subprocess.run([str(PROBE),key[2]],capture_output=True,text=True,timeout=2,check=True)
                    rows=json.loads(p.stdout)['windows']
                    if not isinstance(rows,list) or len(rows)>4096:raise ValueError('Invalid XRes response')
                    cached=(now,rows)
                except (OSError,ValueError,KeyError,subprocess.SubprocessError):cached=(now,[])
                self.cache[key]=cached
            for window in items:
                original=window['transport_pid'];matches={}
                for row in cached[1]:
                    try:
                        if window.get('app_id','').casefold() not in {s.casefold() for s in row['classes']} or row['title']!=window.get('title'):continue
                        if type(row['pid']) is not int or row['pid']<=0:continue
                        if type(row.get('xid')) is not int or row['xid']<=0:continue
                        node=self.info(row['pid'])
                        if node['start']!=row['start'] or Path(node['exe']).name in PROXIES:continue
                        matches[(row['pid'],node['start'])]=row
                    except (OSError,KeyError,TypeError,AttributeError):continue
                window['transport_pid']=original
                if len(matches)==1:
                    row=next(iter(matches.values()));window.update(pid=row['pid'],pid_resolution='xres',x11_window=row['xid'])
                else:window.update(pid=None,pid_resolution='unknown')
        self.cache={k:v for k,v in self.cache.items() if k in groups}
        return result
