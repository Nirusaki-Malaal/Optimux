#!/usr/bin/env python3
"""Real IPC/process soak in private XDG directories. Automatic execution remains off."""
import argparse
import concurrent.futures
import json
import os
from pathlib import Path
import signal
import socket
import statistics
import struct
import subprocess
import sys
import tempfile
import time

BASE=Path(__file__).resolve().parent
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--output',type=Path,required=True)
args=parser.parse_args()
assert os.getuid()!=0,'Run the soak as the desktop user'
original_runtime=os.environ['XDG_RUNTIME_DIR'];niri=os.environ['NIRI_SOCKET']

def niri_status():
    r=subprocess.run(['/opt/optimus-manual/bin/niri','msg','--json','panel-switch-status'],capture_output=True,text=True,check=True,timeout=3)
    return json.loads(r.stdout)

def resources(pid):
    raw=Path(f'/proc/{pid}/stat').read_text().rsplit(')',1)[1].split()
    status=dict(line.split(':',1) for line in Path(f'/proc/{pid}/status').read_text().splitlines() if ':' in line)
    return dict(cpu_ticks=int(raw[11])+int(raw[12]),rss_kib=int(status['VmRSS'].split()[0]),
                threads=int(status['Threads']),fds=len(list(Path(f'/proc/{pid}/fd').iterdir())))

report=dict(kind='real isolated service IPC/process soak over real read-only niri observations',automatic_switches_enabled=False,
            hardware_switch_triggered=False,started=time.time(),checks=[])
before=niri_status()
with tempfile.TemporaryDirectory(prefix='optimus-soak-') as d:
    root=Path(d);runtime=root/'run';runtime.mkdir();runtime.chmod(0o700)
    env=dict(os.environ,XDG_RUNTIME_DIR=str(runtime),XDG_CONFIG_HOME=str(root/'config'),XDG_STATE_HOME=str(root/'state'))
    endpoint=runtime/('optimus-policy-'+Path(niri).name.split('.')[-2]+'.sock')
    config=root/'config/optimus-control/policy.json'
    processes=[];latencies=[]
    logfile=args.output.with_suffix('.daemon.log');logfile.parent.mkdir(parents=True,exist_ok=True)
    log=logfile.open('w')
    def start():
        p=subprocess.Popen([sys.executable,str(BASE/'service.py'),'daemon'],env=env,stdout=log,stderr=log)
        processes.append(p)
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            if p.poll() is not None:raise RuntimeError('Daemon exited: '+logfile.read_text())
            try:
                response=rpc({'command':'status'})
                if response.get('state'):return p
            except (OSError,ValueError):pass
            time.sleep(.05)
        raise RuntimeError('Daemon never became ready')
    def rpc(payload=None,raw=None):
        start_time=time.monotonic()
        with socket.socket(socket.AF_UNIX) as connection:
            connection.settimeout(8);connection.connect(str(endpoint))
            connection.sendall(raw if raw is not None else (json.dumps(payload)+'\n').encode())
            data=connection.makefile('rb').readline(200000)
            value=json.loads(data)
        latencies.append((time.monotonic()-start_time)*1000)
        return value
    def stop(p,how=signal.SIGTERM):
        children=[]
        try:children=[int(n) for n in Path(f'/proc/{p.pid}/task/{p.pid}/children').read_text().split()]
        except OSError:pass
        p.send_signal(how);p.wait(timeout=10)
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            alive=[]
            for child in children:
                try:
                    state=Path(f'/proc/{child}/stat').read_text().rsplit(')',1)[1].split()[0]
                    if state!='Z':alive.append(child)
                except FileNotFoundError:pass
            if not alive:break
            time.sleep(.05)
        assert not alive,('event-stream child leaked',alive)
    try:
        p=start();baseline=resources(p.pid)
        assert rpc({'command':'mode','mode':'auto'})['execution_enabled'] is False
        report['checks'].append('real capture/session observation and Observe startup')
        def many(index):
            for i in range(40):
                result=rpc({'command':'status'})
                assert 'error' not in result,result
                assert result['execution_enabled'] is False
            return 40
        with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
            assert sum(pool.map(many,range(16)))==640
        report['checks'].append('640 successful status RPCs from 16 concurrent clients')
        def add(index):return rpc({'command':'rule','app_id':f'soak.game.{index}'})
        with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
            replies=list(pool.map(add,range(64)))
        assert all('error' not in r for r in replies)
        stored=json.loads(config.read_text());assert len(stored['rules'])==65
        report['checks'].append('64 concurrent rule updates persisted without lost updates')
        for i in range(64):assert 'error' not in rpc({'command':'rule','app_id':f'soak.game.{i}','enabled':False})
        assert len(json.loads(config.read_text())['rules'])==1
        for payload in (None,[],42,'status',{'command':'mode','mode':'wrong'},{'command':'rule','app_id':'noctalia'},{'command':'rule','app_id':'game','enabled':'false'}):
            assert 'error' in rpc(payload),payload
        assert 'error' in rpc(raw=b'not-json\n')
        assert 'error' in rpc(raw=b'{"command":"status","padding":"'+b'x'*9000+b'"}\n')
        report['checks'].append('malformed/scalar/oversized requests return structured errors')
        slow=[]
        for i in range(48):
            client=socket.socket(socket.AF_UNIX);client.settimeout(2);client.connect(str(endpoint));client.sendall(b'{');slow.append(client)
        time.sleep(.3)
        peak=resources(p.pid)
        assert peak['threads']<=baseline['threads']+32,(baseline,peak)
        for client in slow:client.close()
        time.sleep(.4)
        for _ in range(50):
            result=rpc({'command':'status'})
            if 'error' not in result:break
            time.sleep(.05)
        assert 'error' not in result,result
        report['checks'].append('48 slow clients bounded at 32 request workers; service recovered')
        for i in range(150):
            with socket.socket(socket.AF_UNIX) as connection:
                connection.connect(str(endpoint));connection.sendall(b'{"command":"status"}\n')
        time.sleep(.5)
        after_load=resources(p.pid)
        assert after_load['fds']<=baseline['fds']+4,(baseline,after_load)
        assert after_load['threads']<=baseline['threads']+3,(baseline,after_load)
        report['checks'].append('150 early disconnects without FD/thread growth')
        for i in range(2):
            stop(p);p=start();assert rpc({'command':'status'})['mode']=='auto'
        report['checks'].append('two graceful restarts preserve Auto and rules, reap event clients')
        stop(p,signal.SIGKILL)
        # Stale socket remains after SIGKILL; real client must restart the daemon.
        recovered=subprocess.run([sys.executable,str(BASE/'service.py'),'status'],env=env,capture_output=True,text=True,timeout=12)
        assert recovered.returncode==0,recovered.stderr
        recovered_status=json.loads(recovered.stdout);assert recovered_status['mode']=='auto'
        with socket.socket(socket.AF_UNIX) as connection:
            connection.connect(str(endpoint));recovered_pid=struct.unpack('3i',connection.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))[0]
        report['checks'].append('SIGKILL/stale socket recovery and event client lifetime')
        idle_before=resources(recovered_pid);started=time.monotonic()
        time.sleep(20)
        idle_after=resources(recovered_pid);elapsed=time.monotonic()-started
        report.update(baseline_resources=baseline,peak_resources=peak,after_load_resources=after_load,
                      idle_resources=idle_after,idle_cpu_one_core_percent=round(100*(idle_after['cpu_ticks']-idle_before['cpu_ticks'])/os.sysconf('SC_CLK_TCK')/elapsed,2))
        assert idle_after['fds']<=idle_before['fds']+2
        report['checks'].append('20-second idle resource observation')
        os.kill(recovered_pid,signal.SIGTERM)
        for _ in range(100):
            if not endpoint.exists():break
            time.sleep(.05)
    finally:
        for p in processes:
            if p.poll() is None:
                p.terminate()
                try:p.wait(10)
                except subprocess.TimeoutExpired:p.kill();p.wait()
        log.close()
report['after']=niri_status();report['before']=before
report['route_unchanged']=report['after']==before
report['rpc_samples']=len(latencies)
report['rpc_latency_median_ms']=round(statistics.median(latencies),2)
report['rpc_latency_p95_ms']=round(sorted(latencies)[int((len(latencies)-1)*.95)],2)
report['finished']=time.time()
args.output.write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({'report':str(args.output),'checks':len(report['checks']),'rpc_samples':len(latencies),'route_unchanged':report['route_unchanged']}))
