"""Policy/service regression tests. Hardware and desktop boundary doubles are explicit."""
import copy
import io
import json
import os
from pathlib import Path
import queue
import random
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch
import service
from adapters import niri as niri_adapter
from engine import Engine


def bare_service(directory):
    s=service.PolicyService.__new__(service.PolicyService)
    s.lock=threading.RLock();s.engine=Engine();s.config=copy.deepcopy(service.DEFAULT)
    s.identity={'boot':'fixture'};s.status={};s.busy=False;s.worker=None
    s.stop=threading.Event();s.completed=queue.Queue();s.last_sample=None;s.last_decision=None
    s.compositor_fd=os.pidfd_open(os.getpid());s.revision=0;s.pending_completion=None;s.submission_started=False
    s.maintain_session=Mock()  # Desktop recovery is covered separately in test_resume.
    return s

class TransactionTests(unittest.TestCase):
    def test_failed_persistence_does_not_change_mode(self):
        with tempfile.TemporaryDirectory() as d:
            s=bare_service(d);old=copy.deepcopy(s.config)
            try:
                with patch.object(service,'atomic_json',side_effect=OSError('disk full')):
                    with self.assertRaises(OSError):s.command({'command':'mode','mode':'auto'})
                self.assertEqual(s.config,old)
            finally:os.close(s.compositor_fd)
    def test_failed_persistence_does_not_add_rule(self):
        with tempfile.TemporaryDirectory() as d:
            s=bare_service(d);old=copy.deepcopy(s.config)
            try:
                with patch.object(service,'atomic_json',side_effect=OSError('disk full')):
                    with self.assertRaises(OSError):s.command({'command':'rule','app_id':'test.game'})
                self.assertEqual(s.config,old)
            finally:os.close(s.compositor_fd)
    def test_nonobject_requests_are_structured_validation_failures(self):
        with tempfile.TemporaryDirectory() as d:
            s=bare_service(d)
            try:
                for payload in (None,[],42,'status'):
                    with self.subTest(payload=payload),self.assertRaises(ValueError):s.command(payload)
            finally:os.close(s.compositor_fd)
    def test_config_schema_rejects_nonboolean_rule(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'policy.json';config=copy.deepcopy(service.DEFAULT)
            config['rules'][0]['enabled']='false';p.write_text(json.dumps(config))
            with patch.object(service,'config_path',return_value=p),self.assertRaises(ValueError):service.load_config()
    def test_parallel_atomic_writes_are_valid_complete_documents(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'state.json';errors=[];barrier=threading.Barrier(12)
            def write(index):
                try:
                    barrier.wait();service.atomic_json(p,{'writer':index,'payload':'x'*20000})
                except Exception as error:errors.append(error)
            threads=[threading.Thread(target=write,args=(i,)) for i in range(12)]
            for t in threads:t.start()
            for t in threads:t.join()
            self.assertEqual(errors,[])
            self.assertIn(json.loads(p.read_text())['writer'],range(12))

class OperatorEnableTests(unittest.TestCase):
    def test_explicit_enable_keeps_hardware_proof_separate(self):
        with tempfile.TemporaryDirectory() as d:
            s=bare_service(d)
            s.observer=Mock()
            s.observer.collect.return_value=dict(route='intel',panel_settings=[1920,1200,165000,1.25],inhibitors=[])
            try:
                with patch.object(service,'config_path',return_value=Path(d)/'policy.json'), patch.object(service.executor,'desktop_ready',return_value=True), patch.object(service.executor,'identity',return_value=s.identity):
                    result=s.command({'command':'enable'})
                self.assertTrue(result['execution_enabled'])
                self.assertEqual(result['mode'],'auto')
                self.assertNotIn('commissioned_identity',s.config)
                s.identity={'boot':'new session'}
                self.assertFalse(s.commissioned())
            finally:os.close(s.compositor_fd)

    def test_recovery_and_busy_reject_enable(self):
        with tempfile.TemporaryDirectory() as d:
            s=bare_service(d)
            try:
                for busy,recovery in ((True,False),(False,True)):
                    s.busy=busy;s.recovery_gate=recovery
                    with self.assertRaises(ValueError):s.command({'command':'enable'})
                self.assertFalse(s.config['execution_enabled'])
            finally:os.close(s.compositor_fd)

    def test_unready_desktop_cannot_enable(self):
        with tempfile.TemporaryDirectory() as d:
            s=bare_service(d);s.observer=Mock()
            s.observer.collect.return_value=dict(route='intel',panel_settings=[],inhibitors=['sleep pending'])
            try:
                with self.assertRaises(ValueError):s.command({'command':'enable'})
                self.assertFalse(s.config['execution_enabled'])
            finally:os.close(s.compositor_fd)

class ProcessTests(unittest.TestCase):
    def test_real_zombie_does_not_keep_a_demand_lease(self):
        child=subprocess.Popen(['python3','-c','pass'])
        try:
            # Leave exited child unreaped, so /proc still exists.
            for _ in range(100):
                if Path(f'/proc/{child.pid}/stat').read_text().rsplit(')',1)[1].split()[0]=='Z':break
                time.sleep(.01)
            with self.assertRaises(FileNotFoundError):service.process_info(child.pid)
        finally:child.wait()
    def test_process_identity_has_stable_start_time(self):
        child=subprocess.Popen(['python3','-c','import time; time.sleep(5)'])
        try:
            first=service.process_info(child.pid);second=service.process_info(child.pid)
            self.assertEqual(first['start'],second['start']);self.assertEqual(first['pid'],child.pid)
        finally:child.terminate();child.wait()

class WorkerRaceTests(unittest.TestCase):
    def test_manual_override_during_preflight_cancels_unsubmitted_work(self):
        with tempfile.TemporaryDirectory() as d:
            directory=Path(d);s=bare_service(d);s.config.update(mode='auto',execution_enabled=True,commissioned_identity=s.identity)
            entered=threading.Event();release=threading.Event();executed=[];calls=[0]
            sample=dict(route='intel',phase='idle',generation='g',panel_settings=[1920,1200,165002,1.25],
                        ac=True,inhibitors=[],demands=['game'],unknown_workload=False,applications=[],available_apps=[])
            class Observer:
                def collect(self,rules):
                    calls[0]+=1
                    if calls[0]==2:
                        entered.set();release.wait(5)
                    return copy.deepcopy(sample)
            class Events:
                def run(self):pass
            class EngineDouble:
                since=0
                def reset_candidate(self):pass
                def decide(self,*args):return dict(state='ready',reason='fixture candidate',recommendation='nvidia')
            s.events=Events();s.observer=Observer();s.engine=EngineDouble()
            with patch.object(service,'state_dir',return_value=directory),patch.object(service,'paths',return_value=directory/'service.sock'),patch.object(service,'config_path',return_value=directory/'config.json'),patch.object(service.executor,'execute',side_effect=lambda *a:executed.append(a)):
                loop=threading.Thread(target=s.loop);loop.start()
                self.assertTrue(entered.wait(3),'Worker never entered fresh admission')
                s.command({'command':'mode','mode':'manual'});s.stop.set();release.set()
                loop.join(5)
                if s.worker:s.worker.join(5)
                self.assertFalse(loop.is_alive());self.assertEqual(executed,[])
            os.close(s.compositor_fd)

class RandomTraceTests(unittest.TestCase):
    def test_randomized_admission_invariants(self):
        randomizer=random.Random(20261129)
        checks=0;recommendations=0
        for trace in range(100):
            e=Engine();now=0;route='intel';demand=[]
            for index in range(1000):
                now+=randomizer.choice([.1,1,2,3,10])
                if randomizer.random()<.01:route=randomizer.choice(['intel','nvidia',None])
                if randomizer.random()<.03:demand=randomizer.choice([[],['game'],['game','game2']])
                sample=dict(route=route,generation=str(trace),demands=demand,
                            ac=randomizer.choice([True]*8+[False,None]),unknown_workload=randomizer.random()<.05,
                            inhibitors=randomizer.choice([[]]*15+[['capture'],['locked'],['unknown']]))
                mode=randomizer.choice(['auto']*20+['manual']);result=e.decide(sample,mode,now)
                if result['recommendation']:
                    recommendations+=1
                    self.assertEqual(mode,'auto');self.assertFalse(sample['inhibitors']);self.assertFalse(sample['unknown_workload'])
                    self.assertIn(sample['route'],('intel','nvidia'));self.assertNotEqual(sample['route'],result['recommendation'])
                    if result['recommendation']=='nvidia':self.assertIs(sample['ac'],True)
                    self.assertGreaterEqual(now-e.since,e.timing.residence)
                checks+=1
        self.assertEqual(checks,100000);self.assertGreater(recommendations,100)

class ModeActivationTests(unittest.TestCase):
    def test_auto_uses_fresh_route_instead_of_reclassifying_prior_manual_switch(self):
        with tempfile.TemporaryDirectory() as directory:
            s=bare_service(directory)
            stale=dict(route='intel',phase='idle',generation='g',panel_settings=[1920,1200,165002,1.25],
                       ac=True,inhibitors=[],demands=[],unknown_workload=False,applications=[],available_apps=[])
            fresh=dict(stale,route='nvidia')
            s.last_sample=copy.deepcopy(stale)
            calls=[]
            def collect(rules):
                calls.append(rules)
                if len(calls)==1:
                    s.command({'command':'mode','mode':'auto'})
                    return copy.deepcopy(stale)
                s.stop.set()
                return copy.deepcopy(fresh)
            s.observer=Mock();s.observer.collect.side_effect=collect
            s.events=Mock()
            try:
                with patch.object(service,'atomic_json'),patch.object(service,'state_dir',return_value=Path(directory)),patch.object(service,'paths',return_value=Path(directory)/'fixture.sock'):
                    s.loop()
                self.assertEqual(len(calls),2)
                self.assertEqual(s.config['mode'],'auto')
                self.assertEqual(s.status['current_route'],'nvidia')
                self.assertEqual(s.status['desired_route'],'intel')
                self.assertEqual(s.status['state'],'qualifying')
                self.assertIsNone(s.worker)
            finally:os.close(s.compositor_fd)

    def test_later_external_route_change_still_restores_manual_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            s=bare_service(directory);s.config['mode']='auto'
            s.last_sample=dict(route='nvidia')
            sample=dict(route='intel',phase='idle',generation='g',panel_settings=[1920,1200,165002,1.25],
                        ac=True,inhibitors=[],demands=[],unknown_workload=False,applications=[],available_apps=[])
            def collect(rules):
                s.stop.set();return sample
            s.observer=Mock();s.observer.collect.side_effect=collect;s.events=Mock()
            try:
                with patch.object(service,'atomic_json'),patch.object(service,'state_dir',return_value=Path(directory)),patch.object(service,'paths',return_value=Path(directory)/'fixture.sock'):
                    s.loop()
                self.assertEqual(s.config['mode'],'manual')
                self.assertEqual(s.status['state'],'manual')
            finally:os.close(s.compositor_fd)

class LeaseTests(unittest.TestCase):
    def setUp(self):
        self.observer=service.Observer(None)
        self.info=dict(pid=42,start='123',ppid=1,exe='/game')
        self.window=dict(app_id='test.game',pid=42,layout={'tile_pos_in_workspace_view':[0,0]})
        self.rule=[dict(app_id='test.game',enabled=True)]
    def test_counter_rollback_does_not_create_false_rendering_proof(self):
        with patch.object(niri_adapter,'process_info',return_value=self.info),patch.object(niri_adapter,'nvidia_render_evidence',side_effect=[{'engine':1000},{'engine':800},{'engine':900},{'engine':1001}]):
            for _ in range(3):
                leases,unknown=self.observer.observe_leases([self.window],self.rule)
                self.assertTrue(unknown);self.assertFalse(leases[0]['verified'])
            leases,unknown=self.observer.observe_leases([self.window],self.rule)
            self.assertFalse(unknown);self.assertTrue(leases[0]['verified'])
    def test_matching_window_with_unknown_pid_is_not_idle(self):
        window=dict(self.window,pid=None)
        leases,unknown=self.observer.observe_leases([window],self.rule)
        self.assertTrue(unknown);self.assertFalse(leases)
    def test_executable_restriction_applies_to_existing_lease(self):
        self.observer.leases[(42,'123')]=dict(self.info,app_id='test.game',verified=True)
        with patch.object(niri_adapter,'process_info',return_value=self.info):
            leases,_=self.observer.observe_leases([], [dict(app_id='test.game',executable='/other')])
        self.assertEqual(leases,[])
    def test_shell_and_ui_excluded_even_with_wildcard_rule(self):
        for app in service.EXCLUDED:
            with self.subTest(app=app),patch.object(niri_adapter,'process_info',side_effect=AssertionError('Excluded process was inspected')):
                self.observer.observe_leases([dict(self.window,app_id=app)],[dict(app_id='*')])
        self.assertFalse(self.observer.leases)
    def test_exec_in_same_real_pid_invalidates_old_lease(self):
        child=subprocess.Popen(['python3','-u','-c','import os,sys; print("ready",flush=True); sys.stdin.readline(); os.execv("/usr/bin/sleep",["sleep","5"])'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
        try:
            self.assertEqual(child.stdout.readline().strip(),'ready')
            before=service.process_info(child.pid)
            self.observer.leases[(child.pid,before['start'])]=dict(before,app_id='test.game',verified=True)
            child.stdin.write('exec\n');child.stdin.flush()
            for _ in range(100):
                if service.process_info(child.pid)['exe']!=before['exe']:break
                time.sleep(.01)
            leases,unknown=self.observer.observe_leases([],self.rule)
            self.assertFalse(leases);self.assertFalse(self.observer.leases)
        finally:
            child.terminate();child.wait();child.stdin.close();child.stdout.close()
    def test_fdinfo_deduplication_and_malformed_counters(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);proc=root/'proc';pci=root/'pci';fds=proc/'42/fdinfo';fds.mkdir(parents=True)
            device=pci/'0000:01:00.0';device.mkdir(parents=True);(device/'vendor').write_text('0x10de')
            prefix='drm-pdev: 0000:01:00.0\ndrm-client-id: 7\n'
            for i,value in enumerate(['1000 ns','800 ns','-4 ns','','bad ns','100 ms','1001']):
                (fds/str(i)).write_text(prefix+'drm-engine-gr: '+value+'\n')
            counters=service.nvidia_render_evidence(42,proc,pci)
            self.assertEqual(list(counters.values()),[1001])

class LifecycleTests(unittest.TestCase):
    def test_broken_event_stream_child_is_reaped_and_stop_prevents_reconnect(self):
        with tempfile.TemporaryDirectory() as d:
            binary=Path(d)/'fake-niri'
            binary.write_text('#!/usr/bin/python3\nimport time\nprint("null",flush=True)\ntime.sleep(20)\n');binary.chmod(0o755)
            events=service.Events();children=[];original=subprocess.Popen
            def spawn(*args,**kwargs):
                p=original(*args,**kwargs);children.append(p);return p
            with patch.object(niri_adapter,'NIRI',str(binary)),patch.object(service.subprocess,'Popen',side_effect=spawn):
                thread=threading.Thread(target=events.run);thread.start()
                for _ in range(200):
                    if children and children[0].poll() is not None:break
                    time.sleep(.01)
                events.close();thread.join(3)
                self.assertFalse(thread.is_alive());self.assertTrue(children)
                self.assertTrue(all(p.poll() is not None for p in children))
                self.assertFalse(events.connected);self.assertIsNone(events.casts)
    def test_stale_snapshot_cannot_complete_or_reverse_own_transition(self):
        with tempfile.TemporaryDirectory() as d:
            s=bare_service(d);s.busy=True
            sample=dict(started_at=10,route='intel',phase='idle')
            s.completed.put(dict(ok=True,error=None,acted=True,target='nvidia',finished_at=20))
            try:
                with patch.object(service,'paths',return_value=Path(d)/'policy.sock'):
                    self.assertFalse(s.consume_completions(sample,21));self.assertTrue(s.busy)
                    sample.update(started_at=22,route='nvidia')
                    self.assertTrue(s.consume_completions(sample,23));self.assertFalse(s.busy)
                    self.assertEqual(s.engine.since,23)
            finally:os.close(s.compositor_fd)
    def test_failed_admitted_operation_keeps_recovery_journal(self):
        with tempfile.TemporaryDirectory() as d:
            s=bare_service(d);s.busy=True
            try:
                with patch.object(service,'paths',return_value=Path(d)/'policy.sock'):
                    s.journal_path().write_text('{}')
                    s.completed.put(dict(ok=False,error='fixture failure',acted=True,target='nvidia',finished_at=20))
                    self.assertTrue(s.consume_completions(dict(started_at=22,route='intel',phase='idle'),23))
                    self.assertTrue(s.recovery_gate);self.assertTrue(s.journal_path().exists());self.assertFalse(s.commissioned())
            finally:os.close(s.compositor_fd)

class ExecutorTests(unittest.TestCase):
    def test_transient_shell_readiness_retries_without_reissuing_hardware_switch(self):
        import executor
        from types import SimpleNamespace
        fixture=dict(boot_id='fixture')
        replies=[{'outputs':[{'output':'eDP-1','scanout_device':'/dev/dri/card1'}]}, {'eDP-1':{'name':'eDP-1','logical':{}}}]
        with tempfile.TemporaryDirectory() as d,patch.object(executor,'identity',return_value=fixture),patch.object(executor,'query',side_effect=replies),patch.object(Path,'read_text',return_value='0x8086'),patch.object(executor,'desktop_ready',side_effect=[True,subprocess.TimeoutExpired('shell',3),False,True]) as ready,patch.object(executor.subprocess,'run',return_value=SimpleNamespace(returncode=0)) as run,patch.object(executor.time,'sleep'):
            executor.execute('nvidia',[1920,1200,165002,1.25],fixture,str(Path(d)/'log'))
            self.assertEqual(run.call_count,1);self.assertEqual(ready.call_count,4)
    def test_changed_identity_never_invokes_helper(self):
        import executor
        with patch.object(executor,'identity',return_value={'changed':True}),patch.object(executor.subprocess,'run') as run:
            with self.assertRaises(RuntimeError):executor.execute('nvidia',[],{'old':True},'/unused')
            run.assert_not_called()
