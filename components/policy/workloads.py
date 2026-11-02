"""General GPU/video detection. No window-title guessing and no GPU actuation."""
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time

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
    def __init__(self,process_info,gpu_probe=None,media_probe=None):
        self.info=process_info;self.snapshot={};self.next_probe=0;self.leases={}
        self.gpu_probe=gpu_probe;self.media_probe=media_probe
    def probe(self,now):
        if now>=self.next_probe:
            self.next_probe=now+3
            try:
                self.snapshot=valid_probe(self.gpu_probe(now) if self.gpu_probe else dict(state='unknown',processes={}))
            except (OSError,ValueError,subprocess.SubprocessError):self.snapshot=dict(state='unknown',processes={})
        return self.snapshot
    def media_reports(self,now):
        reports={};runtime=Path(os.environ.get('XDG_RUNTIME_DIR',f'/run/user/{os.getuid()}'))
        for path in runtime.glob('optimus-media-*.json'):
            try:
                if path.stat().st_uid!=os.getuid() or path.stat().st_size>4096:continue
                value=json.loads(path.read_text())
                if not isinstance(value,dict):continue
                if type(value.get('updated_at')) not in (int,float) or not math.isfinite(value['updated_at']):continue
                if type(value.get('pid')) is not int or value['pid']<=0:continue
                if path.name!=f"optimus-media-{value['pid']}.json":continue
                if type(value.get('playing')) is not bool:continue
                if any(type(value.get(k)) is not int or not 0<=value[k]<=32768 for k in ('width','height')):continue
                if not 0<=time.time()-value['updated_at']<=6:continue
                pid=int(value['pid']);info=self.info(pid)
                if info['start']!=str(value['start']):continue
                reports[pid]=value
            except (OSError,ValueError,KeyError,TypeError):continue
        return reports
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
            anchors[pid]['visible']|=window.get('layout',{}).get('tile_pos_in_workspace_view') is not None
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
        media_active,media_unknown=self.media_probe.observe(anchors,info,anchor_for) if self.media_probe else (set(),False)
        metadata=self.media_reports(now)
        verified=set();details=[]
        for pid,anchor in anchors.items():
            clients=anchor['clients'];graphics=any(c.get('graphics') is True for c in clients)
            if graphics:verified.add(pid)
            app=anchor['app'];node=anchor['info'];key=(pid,node['start'])
            video=any((c.get('decoder_percent') or 0)>0 for c in clients)
            media=metadata.get(pid,{})
            highres=(media.get('playing') is True and max(media.get('width',0),media.get('height',0))>=3840 and min(media.get('width',0),media.get('height',0))>=2160)
            steam=app.startswith('steam_app_') and app.removeprefix('steam_app_').isdecimal() and int(app.removeprefix('steam_app_'))>0
            if not steam:
                for member in anchor['members']:
                    try:
                        env=dict(item.split(b'=',1) for item in (Path('/proc')/str(member)/'environ').read_bytes().split(b'\0') if b'=' in item)
                        if any(env.get(k,b'0').isdigit() and int(env.get(k,b'0'))>0 for k in (b'SteamAppId',b'SteamGameId')):steam=True;break
                    except OSError:pass
            pressure=any((c.get('sm_percent') or 0)>=30 for c in clients)
            # Resolution evidence is independently useful on Intel. A panel
            # promotion does not move an already-created application's decoder.
            category='game' if steam else '4K video' if highres else 'hardware media' if pid in media_active else 'hardware video' if video and graphics else 'graphics load' if pressure and graphics else None
            if category and anchor['visible']:
                previous=self.leases.get(key,{})
                members=dict(previous.get('members',{}));members.update(anchor['members'])
                self.leases[key]=dict(app_id=app,category=category,members=members,last_active=now,game=previous.get('game',False) or category=='game',needs_gpu_telemetry=category in ('hardware video','graphics load'))
            if highres and not graphics:
                details.append(dict(app_id=app,reason='4K playback detected; NVIDIA renderer is not verified. Panel switching alone cannot migrate the decoder.'))
        demands=[]
        for key,lease in list(self.leases.items()):
            alive={pid:start for pid,start in lease['members'].items() if info(pid) is not None and info(pid)['start']==start}
            telemetry_unknown=(lease.get('needs_gpu_telemetry',False) and observation.get('state')=='unknown') or (lease['category']=='hardware media' and media_unknown)
            if not alive or (not lease['game'] and not telemetry_unknown and now-lease['last_active']>8):
                del self.leases[key];continue
            lease['members']=alive
            demands.append(lease['app_id']+' ['+lease['category']+']')
        return dict(demands=sorted(set(demands)),verified_pids=verified,
                    qualified_pids={pid for (pid,start),lease in self.leases.items() if pid in lease['members'] and lease['members'][pid]==start},
                    unknown=(observation.get('state')=='unknown' and any(l.get('needs_gpu_telemetry',False) for l in self.leases.values())) or (media_unknown and any(l['category']=='hardware media' for l in self.leases.values())),
                    details=details,telemetry=observation.get('state','unknown'))
