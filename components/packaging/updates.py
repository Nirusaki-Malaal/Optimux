#!/usr/bin/env python3
"""Queue package changes and stage builds from exact-version recipes."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import subprocess
import time
import uuid

PACKAGES=('niri','kwin','mutter','gnome-shell','nvidia','nvidia-open','nvidia-utils','linux','linux-lts')


def save(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_name('.'+path.name+'.'+uuid.uuid4().hex)
    try:
        with temporary.open('x') as f:json.dump(value,f,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
        temporary.chmod(0o644);temporary.replace(path)
    finally:temporary.unlink(missing_ok=True)


def snapshot():
    p=subprocess.run(['pacman','-Q',*PACKAGES],capture_output=True,text=True,timeout=5)
    return {line.split()[0]:line.split()[1] for line in p.stdout.splitlines() if len(line.split())==2}


def enqueue(queue,targets,versions,notify=False):
    queue.mkdir(parents=True,exist_ok=True)
    with (queue/'.queue.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        old={}
        try:old=json.loads((queue/'request.json').read_text())
        except (OSError,ValueError):pass
        merged=sorted(set(old.get('targets',[]))|set(targets))
        if len(merged)>512:raise ValueError('Too many update targets')
        value=dict(schema=1,id=uuid.uuid4().hex,targets=merged,versions=versions,queued_at=time.time())
        save(queue/'request.json',value)
    if notify:
        try:subprocess.run(['systemctl','start','--no-block','optimus-rebuild.service'],timeout=2,check=False,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        except (OSError,subprocess.SubprocessError):pass
    return value


def worker(queue,state,catalog,allow_root=False,versions_fn=snapshot):
    if os.geteuid()==0 and not allow_root:raise ValueError('Run builds as the dedicated build user')
    state.mkdir(parents=True,exist_ok=True)
    with (state/'.worker.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        recipes=json.loads(catalog.read_text())
        if recipes.get('schema')!=1:raise ValueError('Unsupported recipe schema')
        request=json.loads((queue/'request.json').read_text())
        if request.get('schema')!=1:raise ValueError('Unsupported queue schema')
        if not isinstance(request.get('id'),str) or len(request['id'])!=32 or any(c not in '0123456789abcdef' for c in request['id']):raise ValueError('Invalid queue ID')
        previous={}
        try:previous=json.loads((state/'result.json').read_text())
        except (OSError,ValueError):pass
        if previous.get('request_id')==request['id']:return previous
        versions=versions_fn()
        matches=[r for r in recipes['recipes'] if r.get('match') and all(versions.get(k)==v for k,v in r['match'].items())]
        result=dict(request_id=request['id'],versions=versions,state='unsupported',candidates=[],started=time.time(),active_release_changed=False)
        if matches:
            workspace=state/request['id'];workspace.mkdir()
            result['state']='building';save(state/'result.json',result)
            for recipe in matches:
                name=recipe['id']
                if not name or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-' for c in name):raise ValueError('Invalid recipe ID')
                work=workspace/name;work.mkdir()
                try:
                    with (work/'build.log').open('w') as log:
                        for argv in recipe['commands']:
                            if not isinstance(argv,list) or not argv or not all(isinstance(x,str) and x for x in argv):raise ValueError('Invalid build command')
                            # Recipe files belong to the installed release, not the queued event.
                            command=[x.replace('{workdir}',str(work)) for x in argv]
                            subprocess.run(command,cwd=work,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=recipe.get('timeout_seconds',1200))
                    result['candidates'].append(dict(recipe=name,state='built',workspace=str(work)))
                except (OSError,ValueError,subprocess.SubprocessError) as error:
                    result['candidates'].append(dict(recipe=name,state='failed',error=str(error),workspace=str(work)))
            result['state']='staged' if all(x['state']=='built' for x in result['candidates']) else 'failed'
            if versions_fn()!=versions:result['state']='superseded'
        result['finished']=time.time();save(state/'result.json',result)
        return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=('enqueue','worker'))
    p.add_argument('--queue',type=Path,default=Path('/var/lib/optimus-control-updates'))
    p.add_argument('--state',type=Path,default=Path('/var/lib/optimus-control-build'))
    p.add_argument('--catalog',type=Path,default=Path('/opt/optimus-control/current/share/rebuild-recipes.json'))
    a=p.parse_args()
    if a.command=='enqueue':
        import sys
        targets=[x.strip() for x in sys.stdin.read(65537).splitlines() if x.strip()]
        try:print(json.dumps(enqueue(a.queue,targets,snapshot(),notify=True)))
        except Exception as error:print('Optimus build was not queued: '+str(error),file=sys.stderr)
    else:print(json.dumps(worker(a.queue,a.state,a.catalog),indent=2))


if __name__=='__main__':main()
