"""Game detection and renderer evidence. No GPU actuation."""
import os
from pathlib import Path
import subprocess
import time
from observations import window_is_visible

BASE=Path(__file__).resolve().parent
EXCLUDED={'niri','noctalia','optimus-control','dev.optimus.Control','steam','steamwebhelper'}

def valid_probe(value):
    if not isinstance(value,dict) or value.get('state') not in ('ok','unknown','sleeping') or not isinstance(value.get('processes'),dict):
        raise ValueError('Invalid GPU observation')
    for pid,client in value['processes'].items():
        if not isinstance(pid,str) or not pid.isdecimal() or int(pid)<=0 or not isinstance(client,dict):
            raise ValueError('Invalid GPU process')
        if not isinstance(client.get('start'),str) or not client['start'].isdecimal() or type(client.get('graphics')) is not bool:
            raise ValueError('Invalid GPU identity')
        for field in ('sm_percent','decoder_percent'):
            n=client.get(field)
            if n is not None and (type(n) is not int or not 0<=n<=100):raise ValueError('Invalid utilization')
    return value

class Workloads:
    def __init__(self,process_info,gpu_probe=None):
        self.info=process_info;self.snapshot={};self.next_probe=0;self.leases={}
        self.gpu_probe=gpu_probe
    def probe(self,now):
        if now>=self.next_probe:
            self.next_probe=now+3
            try:
                self.snapshot=valid_probe(self.gpu_probe(now) if self.gpu_probe else dict(state='unknown',processes={}))
            except (OSError,ValueError,subprocess.SubprocessError):self.snapshot=dict(state='unknown',processes={})
        return self.snapshot
    def observe(self,windows,now=None):
        now=time.monotonic() if now is None else now
        observation=self.probe(now);clients=observation.get('processes',{});cache={}
        def info(pid):
            if pid not in cache:
                try:cache[pid]=self.info(pid)
                except OSError:cache[pid]=None
            return cache[pid]
        anchors={}
        for window in windows:
            app=window.get('app_id');pid=window.get('pid')
            if not pid or not app or app in EXCLUDED:continue
            node=info(pid)
            if node is None:continue
            if pid not in anchors:anchors[pid]=dict(pid=pid,info=node,app=app,visible=False,clients=[],members={pid:node['start']})
            anchors[pid]['visible']|=window_is_visible(window)
        def anchor_for(pid):
            seen=set()
            for _ in range(64):
                if pid in seen:return None
                seen.add(pid)
                if pid in anchors:return anchors[pid]
                node=info(pid)
                if node is None or node['ppid']<=1:return None
                pid=node['ppid']
            return None
        for raw_pid,client in clients.items():
            try:pid=int(raw_pid)
            except ValueError:continue
            node=info(pid)
            if node is None or node['start']!=str(client.get('start')):continue
            anchor=anchor_for(pid)
            if anchor is None:continue
            anchor['clients'].append(client);anchor['members'][pid]=node['start']
        verified=set()
        for pid,anchor in anchors.items():
            clients=anchor['clients'];graphics=any(c.get('graphics') is True for c in clients)
            if graphics:verified.add(pid)
            app=anchor['app'];node=anchor['info'];key=(pid,node['start'])
            steam=app.startswith('steam_app_') and app.removeprefix('steam_app_').isdecimal() and int(app.removeprefix('steam_app_'))>0
            if not steam:
                for member in anchor['members']:
                    try:
                        env=dict(item.split(b'=',1) for item in (Path('/proc')/str(member)/'environ').read_bytes().split(b'\0') if b'=' in item)
                        if any(env.get(k,b'0').isdigit() and int(env.get(k,b'0'))>0 for k in (b'SteamAppId',b'SteamGameId')):steam=True;break
                    except OSError:pass
            category='game' if steam else None
            if category and anchor['visible']:
                previous=self.leases.get(key,{})
                members=dict(previous.get('members',{}));members.update(anchor['members'])
                self.leases[key]=dict(app_id=app,category=category,members=members,last_active=now,game=previous.get('game',False) or category=='game',needs_gpu_telemetry=False)
        demands=[]
        for key,lease in list(self.leases.items()):
            alive={pid:start for pid,start in lease['members'].items() if info(pid) is not None and info(pid)['start']==start}
            if lease['category']!='game' or not alive:
                del self.leases[key];continue
            lease['members']=alive
            demands.append(lease['app_id']+' ['+lease['category']+']')
        return dict(demands=sorted(set(demands)),verified_pids=verified,
                    qualified_pids={pid for (pid,start),lease in self.leases.items() if pid in lease['members'] and lease['members'][pid]==start},
                    unknown=False,
                    details=[],telemetry=observation.get('state','unknown'))
