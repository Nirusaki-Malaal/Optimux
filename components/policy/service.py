#!/usr/bin/env python3
"""Session-local automatic policy service and CLI. Starts in Observe mode."""
import argparse
import copy
import fcntl
import fnmatch
import hashlib
import json
import logging
import queue
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import signal
import select
import socket
import socketserver
import struct
import subprocess
import sys
import threading
import tempfile
import time
from engine import Engine

BASE = Path(__file__).resolve().parent
from constants import EXCLUDED
from adapters import load
adapter=load()
# Kept for existing validation tools.
Observer=adapter.Observer
Events=adapter.Events
compositor_context=adapter.compositor_context
executor=adapter.executor
DEFAULT = dict(version=1,mode='manual',execution_enabled=False,
               rules=[dict(app_id='steam_app_*', enabled=True, label='Steam games')])


def paths():
    runtime = Path(os.environ.get('XDG_RUNTIME_DIR',f'/run/user/{os.getuid()}'))
    name=adapter.endpoint_name()
    if not name or Path(name).name!=name:raise ValueError('Invalid session endpoint')
    return runtime/name

def __getattr__(name):
    if name in ('process_info','nvidia_render_evidence','query'):return getattr(adapter,name)
    raise AttributeError(name)

def config_path():
    return Path(os.environ.get('XDG_CONFIG_HOME',str(Path.home()/'.config')))/'optimus-control/policy.json'


def state_dir():
    return Path(os.environ.get('XDG_STATE_HOME',str(Path.home()/'.local/state')))/'optimus-control'


def atomic_json(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    name=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',dir=path.parent,prefix='.'+path.name+'.',delete=False) as stream:
            name=Path(stream.name)
            json.dump(value,stream,indent=2);stream.write('\n')
        os.replace(name,path)
    finally:
        if name is not None:name.unlink(missing_ok=True)


def validate_config(config):
    if not isinstance(config,dict) or type(config.get('version')) is not int or config['version']!=1:
        raise ValueError('Unsupported policy configuration')
    if config.get('mode') not in ('auto','manual') or not isinstance(config.get('rules'),list):
        raise ValueError('Invalid policy mode/rules configuration')
    if type(config.get('execution_enabled',False)) is not bool:
        raise ValueError('execution_enabled must be boolean')
    if len(config['rules'])>256:raise ValueError('At most 256 application rules are supported')
    seen=set()
    for rule in config['rules']:
        if not isinstance(rule,dict):raise ValueError('Application rules must be objects')
        app=rule.get('app_id')
        if not isinstance(app,str) or not app or len(app)>200 or app in seen or app in EXCLUDED:
            raise ValueError('Invalid, duplicated or excluded application rule')
        if type(rule.get('enabled',True)) is not bool:raise ValueError('Rule enabled must be boolean')
        if rule.get('executable') is not None and (not isinstance(rule['executable'],str) or not Path(rule['executable']).is_absolute()):
            raise ValueError('Executable restriction must be an absolute path')
        seen.add(app)
    return config


def load_config():
    path=config_path()
    if not path.exists():atomic_json(path,DEFAULT)
    return validate_config(json.loads(path.read_text()))



class PolicyServer(socketserver.ThreadingUnixStreamServer):
    request_queue_size=128
    daemon_threads=True
    def __init__(self,*args,**kwargs):
        self.slots=threading.BoundedSemaphore(32)
        super().__init__(*args,**kwargs)
    def process_request(self,request,address):
        if not self.slots.acquire(blocking=False):
            try:
                request.settimeout(.2);request.sendall(b'{"error":"Service busy; retry shortly"}\n')
            except OSError:pass
            self.shutdown_request(request);return
        try:super().process_request(request,address)
        except Exception:
            self.slots.release();raise
    def process_request_thread(self,request,address):
        try:super().process_request_thread(request,address)
        finally:self.slots.release()





class ResumeMonitor:
    def __init__(self):
        self.sleep_offset = self.offset()

    @staticmethod
    def offset():
        return time.clock_gettime(time.CLOCK_BOOTTIME) - time.monotonic()

    def resumed(self):
        offset = self.offset()
        detected = offset - self.sleep_offset > 0.5
        self.sleep_offset = offset
        return detected


class PolicyService:
    def __init__(self):
        self.lock=threading.RLock();self.engine=Engine();self.config=load_config();self.status={};self.busy=False
        self.events=Events();self.observer=Observer(self.events);self.last_decision=None;self.stop=threading.Event();self.compositor_fd=compositor_context();self.identity=executor.identity();self.completed=queue.Queue();self.last_sample=None;self.worker=None;self.revision=0;self.pending_completion=None;self.submission_started=False;self.persistence_error=None;self.recovery_gate=self.journal_path().exists();self.resume_monitor=ResumeMonitor();self.resume_pending=False
    def journal_path(self):
        return paths().with_suffix('.transition.json')
    def commissioned(self):
        return getattr(adapter,'AUTO_SUPPORTED',True) and not getattr(self,'persistence_error',None) and not getattr(self,'recovery_gate',False) and self.config.get('execution_enabled') is True and (self.config.get('commissioned_identity')==self.identity or self.config.get('operator_authorized_identity')==self.identity)
    def commit_config(self,config):
        validate_config(config)
        try:atomic_json(config_path(),config)
        except OSError as error:
            self.persistence_error=str(error);self.engine.reset_candidate();raise
        self.persistence_error=None
        self.config=config
        self.revision=getattr(self,'revision',0)+1
        self.engine.reset_candidate()
    def command(self,request):
        if not isinstance(request,dict):raise ValueError('Request must be a JSON object')
        with self.lock:
            command=request.get('command')
            if command=='mode':
                mode=request.get('mode')
                if mode not in ('auto','manual'):raise ValueError('Mode must be auto or manual')
                if mode=='auto' and not getattr(adapter,'AUTO_SUPPORTED',True):raise ValueError('Automatic policy is not available for this compositor yet')
                previous=self.config['mode']
                config=copy.deepcopy(self.config);config['mode']=mode;self.commit_config(config)
                if mode=='auto' and previous!='auto':
                    self.last_sample=None
                self.status.update(state='refreshing',reason='Checking workloads for Auto' if mode=='auto' else 'Manual control; automatic policy is paused',desired_route=None,recommendation=None,countdown_seconds=None)
            elif command=='rule':
                app=request.get('app_id');enabled=request.get('enabled',True)
                if not isinstance(app,str) or not app or len(app)>200 or app in EXCLUDED:raise ValueError('Invalid/excluded application ID')
                if type(enabled) is not bool:raise ValueError('Rule enabled must be boolean')
                config=copy.deepcopy(self.config);config['rules']=[r for r in config['rules'] if r['app_id']!=app]
                if enabled:config['rules'].append(dict(app_id=app,enabled=True))
                self.commit_config(config)
                self.status.update(state='refreshing',reason='Application rules updated; refreshing observations',recommendation=None,countdown_seconds=None)
            elif command=='enable':
                if self.busy or getattr(self,'recovery_gate',False):
                    raise ValueError('Settle or recover the current handoff before enabling Auto')
                sample=self.observer.collect(copy.deepcopy(self.config['rules']))
                if sample['inhibitors'] or not executor.desktop_ready(sample['route'],sample['panel_settings'],allow_unbound=True):
                    raise ValueError('Current desktop is not ready for automatic switching')
                if executor.identity()!=self.identity:
                    raise ValueError('Compositor identity changed; restart the policy service')
                config=copy.deepcopy(self.config)
                config.update(mode='auto',execution_enabled=True,operator_authorized_identity=self.identity,
                              operator_authorized_at=time.time())
                self.commit_config(config)
                self.last_sample=None
                self.status.update(state='refreshing',reason='Automatic switching enabled; checking workloads')
            elif command=='commission':
                reports=request.get('reports',[])
                if not isinstance(reports,list) or len(reports)!=2 or not all(isinstance(p,str) for p in reports):raise ValueError('Provide two verification report paths')
                executor.validate_reports([json.loads(Path(p).read_text()) for p in reports],self.identity)
                config=copy.deepcopy(self.config);config.update(execution_enabled=True,commissioned_identity=self.identity);self.commit_config(config)
            elif command=='reset':
                if self.busy:raise ValueError('Wait for the current handoff to settle')
                if getattr(self,'recovery_gate',False):
                    sample=self.last_sample
                    if not sample or not executor.desktop_ready(sample['route'],sample['panel_settings'],allow_unbound=True):
                        raise ValueError('Interrupted operation: desktop readiness must be verified before reset')
                    self.journal_path().unlink(missing_ok=True);self.recovery_gate=False
                self.engine=Engine();self.revision=getattr(self,'revision',0)+1
            elif command=='observe':
                config=copy.deepcopy(self.config);config['execution_enabled']=False;self.commit_config(config)
            elif command not in ('status',None):raise ValueError('Unknown command')
            return dict(self.status,mode=self.config['mode'],rules=self.config['rules'],execution_enabled=self.commissioned(),rollout='live' if self.commissioned() else 'observe',busy=self.busy)
    def run_transition(self,target,before,revision):
        acted=False
        try:
            with self.lock:
                if self.config['mode']!='auto' or not self.commissioned() or revision!=self.revision:
                    return
                rules=copy.deepcopy(self.config['rules'])
            fresh=self.observer.collect(rules)
            # This is the submission reservation point. A Manual/rule change
            # during telemetry collection cancels work that has not been admitted.
            with self.lock:
                if self.config['mode']!='auto' or not self.commissioned() or revision!=self.revision:return
                if fresh['inhibitors'] or fresh['unknown_workload']:return
                roles=fresh.get('route_roles',{'integrated':'intel','discrete':'nvidia'})
                desired=roles['discrete'] if fresh['demands'] else roles['integrated']
                if desired!=target or fresh['route']==target or (target==roles['discrete'] and fresh['ac'] is not True):return
                if fresh['panel_settings']!=before:return
                atomic_json(self.journal_path(),dict(target=target,before=before,identity=self.identity,owner_pid=os.getpid()))
                self.submission_started=True;acted=True
            executor.execute(target,before,self.identity,str(state_dir()/'automatic-switch.log'))
            outcome=dict(ok=True,error=None)
        except Exception as error:
            logging.exception('Automatic transition failed')
            outcome=dict(ok=False,error=str(error))
        finally:
            if 'outcome' not in locals():outcome=dict(ok=True,error='Canceled before submission')
            self.completed.put(dict(outcome,target=target,acted=acted,finished_at=time.monotonic()))
    def consume_completions(self,sample,now):
        while not self.completed.empty():self.pending_completion=self.completed.get_nowait()
        result=getattr(self,'pending_completion',None)
        if result is None:return False
        # A sample collected before the executor finished must not masquerade
        # as an external reversal or resume policy against stale display state.
        if result['acted'] and sample.get('started_at',now)<result['finished_at']:return False
        self.pending_completion=None;self.busy=False;self.submission_started=False;self.transition_target=None
        ok=result['ok']
        if result['acted'] and ok and (sample['route']!=result['target'] or sample['phase']!='idle'):
            ok=False;result['error']='Post-operation route changed or is unsettled'
        if result['acted'] or not ok:
            self.engine.finish(ok,now);self.engine.since=now
        else:self.engine.reset_candidate()
        if result['acted']:
            if ok:self.journal_path().unlink(missing_ok=True)
            else:self.recovery_gate=True
        if not ok:logging.error('Automatic switch failed: %s',result['error'])
        return True
    def maintain_session(self):
        if self.resume_monitor.resumed():
            self.resume_pending = True
            self.engine.reset_candidate()
        with self.lock:
            if self.busy:
                return
        refresh = getattr(adapter, 'refresh_idle_binding', None)
        if refresh is None:
            return
        result = refresh(after_resume=self.resume_pending)
        if result['state'] in ('unbound', 'refreshed', 'reauthorized'):
            self.resume_pending = False
        if result['state'] == 'refreshed':
            self.engine.reset_candidate()
            logging.info('Released retired display binding; no GPU switch submitted')

    def loop(self):
        self.events_thread=threading.Thread(target=self.events.run,daemon=True);self.events_thread.start()
        while not self.stop.is_set():
            if select.select([self.compositor_fd],[],[],0)[0]: return
            try:
                self.maintain_session()
                with self.lock: rules=copy.deepcopy(self.config['rules']);revision=self.revision
                sample=self.observer.collect(rules)
                with self.lock:
                    if revision!=self.revision or rules!=self.config['rules']: self.engine.reset_candidate();continue
                    own_completion=self.consume_completions(sample,time.monotonic())
                    if getattr(self,'persistence_error',None):sample['inhibitors'].append('Policy configuration could not be persisted')
                    if getattr(self,'recovery_gate',False):sample['inhibitors'].append('Previous automatic operation was interrupted or failed; verify the desktop and reset Auto')
                    if self.busy:sample['inhibitors'].append('Automatic handoff and desktop readiness are pending')
                    elif not own_completion and self.last_sample is not None and sample['route']!=self.last_sample['route'] and sample['phase']=='idle':
                        config=copy.deepcopy(self.config);config['mode']='manual';self.commit_config(config)
                    self.last_sample=sample
                    decision=self.engine.decide(sample,self.config['mode'],time.monotonic())
                    if self.busy and getattr(self,'transition_target',None):
                        target=self.transition_target
                        label=sample.get('gpu_labels',{}).get(target,target)
                        decision.update(state='switching',desired_route=target,countdown_seconds=None,
                                        reason=('Switching to ' if self.submission_started else 'Checking switch to ')+label)
                    decision.update(mode=self.config['mode'],rollout='live' if self.commissioned() else 'observe',execution_enabled=self.commissioned(),busy=self.busy,
                                    applications=sample['applications'],available_apps=sample['available_apps'],media_details=sample.get('media_details',[]),gpu_telemetry=sample.get('gpu_telemetry','unknown'),ac=sample['ac'],current_route=sample['route'],
                                    rule_count=len(rules),updated_at=time.time(),boot_id=Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
                                    execution_gate=('Commissioned for this session' if self.config.get('commissioned_identity')==self.identity else 'Enabled by operator for this session') if self.commissioned() else 'Observe rollout: live actuation requires operator-verified reports for both routes in this session')
                    if decision.get('recommendation') and not self.commissioned():
                        decision['reason']='Would switch to '+str(decision['recommendation'])+'; Auto is previewing only'
                    if decision.get('recommendation') and self.commissioned() and not self.busy:
                        self.busy=True;target=decision['recommendation'];self.transition_target=target;before=sample['panel_settings']
                        self.worker=threading.Thread(target=self.run_transition,args=(target,before,self.revision),daemon=False)
                        self.worker.start()
                        decision['busy']=True
                    self.status=decision
                    identity=(decision['state'],decision['reason'],decision.get('recommendation'),decision['mode'])
                    if identity!=self.last_decision:
                        logging.info(json.dumps(decision));self.last_decision=identity
                    atomic_json(state_dir()/('policy-'+paths().stem+'.json'),decision)
            except (OSError,ValueError,RuntimeError,KeyError,TypeError,IndexError,subprocess.SubprocessError) as error:
                with self.lock:
                    self.engine.reset_candidate();self.status=dict(state='unavailable',reason=str(error),updated_at=time.time(),rollout='observe')
                logging.warning('Observation failed: %s',error)
                if not adapter.available(): return
            self.stop.wait(1)


def daemon():
    endpoint=paths();guard=endpoint.with_suffix('.lock').open('a')
    try: fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError: return
    state_dir().mkdir(parents=True,exist_ok=True)
    logging.basicConfig(level=logging.INFO,handlers=[RotatingFileHandler(state_dir()/'policy.log',maxBytes=512000,backupCount=2)])
    service=PolicyService()
    for sig in (signal.SIGTERM,signal.SIGINT):
        signal.signal(sig,lambda *_:service.stop.set())
    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            uid=struct.unpack('3i',self.request.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))[1]
            if uid!=os.getuid(): return
            self.request.settimeout(5)
            try:
                line=self.rfile.readline(8193)
                if len(line)>8192: raise ValueError('Request too large')
                response=service.command(json.loads(line))
            except (OSError,ValueError) as error: response={'error':str(error)}
            try:self.wfile.write((json.dumps(response)+'\n').encode())
            except OSError:pass
    endpoint.unlink(missing_ok=True)
    with PolicyServer(str(endpoint),Handler) as server:
        endpoint.chmod(0o600);server.daemon_threads=True
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try: service.loop()
        finally:
            # Preserve service single-flight ownership until an admitted operation finishes.
            if service.worker is not None:service.worker.join()
            service.events.close()
            if hasattr(service,'events_thread'):service.events_thread.join(3)
            os.close(service.compositor_fd)
            server.shutdown();endpoint.unlink(missing_ok=True)


def client(request,start=True):
    endpoint=paths()
    def connect():
        connection=socket.socket(socket.AF_UNIX)
        connection.settimeout(5)
        try:
            connection.connect(str(endpoint))
            return connection
        except OSError:
            connection.close()
            raise
    try:
        connection=connect()
    except (FileNotFoundError,ConnectionRefusedError):
        if not start: raise
        state_dir().mkdir(parents=True,exist_ok=True)
        with (state_dir()/'policy-launch.log').open('a') as log:
            subprocess.Popen(['python3',str(BASE/'service.py'),'daemon'],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
        for i in range(40):
            try:
                connection=connect();break
            except (FileNotFoundError,ConnectionRefusedError):
                if i==39: raise
                time.sleep(.05)
    with connection:
        connection.sendall((json.dumps(request)+'\n').encode())
        data=connection.makefile('rb').readline(65537)
        result=json.loads(data)
        if 'error' in result: raise RuntimeError(result['error'])
        return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['daemon','status','mode','rule','commission','enable','observe','reset'])
    parser.add_argument('value',nargs='?')
    parser.add_argument('--remove',action='store_true')
    parser.add_argument('--reports',nargs=2)
    args=parser.parse_args()
    if args.command=='daemon': daemon();return
    request=dict(command=args.command)
    if args.command=='mode': request['mode']=args.value
    if args.command=='commission': request['reports']=args.reports or []
    if args.command=='rule': request.update(app_id=args.value,enabled=not args.remove)
    print(json.dumps(client(request),indent=2))

if __name__=='__main__':
    try: main()
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as error:
        print(str(error),file=sys.stderr);raise SystemExit(1)
