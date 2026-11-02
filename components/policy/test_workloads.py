"""Workload decision regressions using explicit process/telemetry fixtures.

These tests do not establish hardware video playback or physical switching.
"""
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from workloads import Workloads, valid_probe
from intel_media import counters,IntelMedia


class WorkloadTests(unittest.TestCase):
    def setUp(self):
        self.nodes={100:dict(start='10',ppid=1),101:dict(start='11',ppid=100)}
        def process(pid):
            if pid not in self.nodes:raise ProcessLookupError(pid)
            return self.nodes[pid]
        self.w=Workloads(process)
        self.w.media_probe=SimpleNamespace(observe=lambda *args:(set(),False))
        self.sample=dict(state='ok',processes={})
        self.w.probe=lambda now:self.sample
        self.media={}
        self.w.media_reports=lambda now:self.media
        self.windows=[dict(app_id='mpv',pid=100,layout=dict(tile_pos_in_workspace_view=[0,0]))]

    def graphics(self,**kw):
        self.sample['processes']={'101':dict(start='11',graphics=True,sm_percent=0,decoder_percent=0,**kw)}

    def test_intel_4k_qualifies_without_nvidia_context(self):
        self.media[100]=dict(playing=True,width=3840,height=2160)
        r=self.w.observe(self.windows,10)
        self.assertEqual(r['demands'],['mpv [4K video]'])
        self.assertEqual(r['verified_pids'],set())
        self.assertIn('cannot migrate',r['details'][0]['reason'])

    def test_small_video_and_paused_4k_do_not_qualify(self):
        for width,height,playing in ((1920,1080,True),(3840,2160,False)):
            self.media[100]=dict(playing=playing,width=width,height=height)
            self.assertEqual(self.w.observe(self.windows,10)['demands'],[])

    def test_independent_media_does_not_need_nvml_and_expires_on_pause(self):
        self.sample=dict(state='unknown',processes={})
        self.media[100]=dict(playing=True,width=3840,height=2160)
        r=self.w.observe(self.windows,10)
        self.assertTrue(r['demands']);self.assertFalse(r['unknown'])
        self.media[100]['playing']=False
        self.assertEqual(self.w.observe(self.windows,19)['demands'],[])

    def test_decoder_child_is_attributed_to_window(self):
        self.graphics();self.sample['processes']['101']['decoder_percent']=20
        self.assertEqual(self.w.observe(self.windows,10)['demands'],['mpv [hardware video]'])

    def test_graphics_context_alone_does_not_trigger(self):
        self.graphics()
        self.assertEqual(self.w.observe(self.windows,10)['demands'],[])

    def test_intel_video_engine_activity_qualifies_without_nvml(self):
        self.w.media_probe=SimpleNamespace(observe=lambda *args:({100},False))
        self.sample=dict(state='sleeping',processes={})
        self.assertEqual(self.w.observe(self.windows,10)['demands'],['mpv [hardware media]'])

    def test_known_intel_game_does_not_block_on_nvidia_rule_provenance(self):
        import service
        from adapters import niri as niri_adapter
        observer=service.Observer(None);observer.general_qualified={100}
        self.windows[0]['app_id']='steam_app_570'
        fixture=dict(pid=100,start='10',ppid=1,exe='/fixture/game')
        with patch.object(niri_adapter,'process_info',return_value=fixture),patch.object(niri_adapter,'nvidia_render_evidence',return_value={}):
            leases,unknown=observer.observe_leases(self.windows,service.DEFAULT['rules'])
        self.assertFalse(unknown)
        self.assertFalse(leases[0]['verified'])

    def test_high_graphics_utilization_qualifies(self):
        self.graphics();self.sample['processes']['101']['sm_percent']=30
        self.assertEqual(self.w.observe(self.windows,10)['demands'],['mpv [graphics load]'])

    def test_reused_client_pid_cannot_prove_rendering(self):
        self.graphics();self.nodes[101]['start']='99'
        r=self.w.observe(self.windows,10)
        self.assertEqual(r['verified_pids'],set())
        self.assertEqual(r['demands'],[])

    def test_game_lease_survives_hidden_window_but_not_process_exit(self):
        self.windows[0]['app_id']='steam_app_570'
        self.assertTrue(self.w.observe(self.windows,10)['demands'])
        self.windows[0]['layout']={}
        self.assertTrue(self.w.observe(self.windows,1000)['demands'])
        self.nodes.clear()
        self.assertEqual(self.w.observe([],1001)['demands'],[])

    def test_never_visible_game_does_not_trigger(self):
        self.windows[0].update(app_id='steam_app_570',layout={})
        self.assertEqual(self.w.observe(self.windows,10)['demands'],[])

    def test_game_child_lifetime_survives_window_process_exit(self):
        self.windows[0]['app_id']='steam_app_570';self.graphics()
        self.w.observe(self.windows,10)
        del self.nodes[100]
        self.assertTrue(self.w.observe([],1000)['demands'])
        del self.nodes[101]
        self.assertEqual(self.w.observe([],1001)['demands'],[])

    def test_excluded_shells_cannot_generate_demand(self):
        self.graphics();self.sample['processes']['101']['sm_percent']=100
        for name in ('niri','noctalia','optimus-control','steam','steamwebhelper'):
            self.windows[0]['app_id']=name
            self.assertEqual(self.w.observe(self.windows,10)['demands'],[])

    def test_unknown_retains_media_lease_instead_of_returning_idle(self):
        self.graphics();self.sample['processes']['101']['decoder_percent']=20
        self.w.observe(self.windows,10)
        self.sample=dict(state='unknown',processes={})
        r=self.w.observe([],1000)
        self.assertTrue(r['unknown']);self.assertTrue(r['demands'])
        self.sample=dict(state='ok',processes={})
        self.assertEqual(self.w.observe([],1001)['demands'],[])

    def test_metadata_identity_schema_and_freshness(self):
        # Uses real files, with process identity supplied by an explicit fixture.
        del self.w.media_reports
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,XDG_RUNTIME_DIR=d):
            path=Path(d)/'optimus-media-100.json'
            good=dict(pid=100,start='10',updated_at=time.time(),playing=True,width=3840,height=2160)
            path.write_text(json.dumps(good))
            self.assertIn(100,self.w.media_reports(0))
            for change in (dict(start='99'),dict(updated_at=time.time()-10),dict(width='3840'),dict(playing=1),dict(pid=True),dict(updated_at=float('nan'))):
                path.write_text(json.dumps(good|change))
                self.assertEqual(self.w.media_reports(0),{},change)
            for bad in ([],None,42):
                path.write_text(json.dumps(bad));self.assertEqual(self.w.media_reports(0),{})

    def test_nvml_schema_rejects_malformed_samples(self):
        good=dict(state='ok',processes={'101':dict(start='11',graphics=True,sm_percent=50,decoder_percent=None)})
        self.assertEqual(valid_probe(good),good)
        for value in ([],{},dict(state='ok',processes={'1':None}),dict(state='ok',processes={'x':{}})):
            with self.assertRaises(ValueError):valid_probe(value)
        for field,value in (('start',11),('graphics',1),('sm_percent',True),('sm_percent',101),('decoder_percent',-1),('decoder_percent','5')):
            bad=json.loads(json.dumps(good));bad['processes']['101'][field]=value
            with self.assertRaises(ValueError):valid_probe(bad)

    def test_intel_counter_parser_deduplicates_and_rejects_invalid_units(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);fd=root/'proc/100/fdinfo';fd.mkdir(parents=True)
            pci=root/'pci/0000:00:02.0';pci.mkdir(parents=True);(pci/'vendor').write_text('0x8086')
            base='drm-pdev: 0000:00:02.0\ndrm-client-id: 7\n'
            (fd/'1').write_text(base+'drm-engine-video: 100 ns\ndrm-engine-render: 900 ns\n')
            (fd/'2').write_text(base+'drm-engine-video: 150 ns\ndrm-engine-video1: 8 us\n')
            result=counters(100,root/'proc',root/'pci')
            self.assertEqual(list(result.values()),[150])
            (pci/'vendor').write_text('0x10de')
            self.assertEqual(counters(100,root/'proc',root/'pci'),{})

    def test_intel_counter_delta_handles_rollback_and_pid_reuse(self):
        scanner=IntelMedia();anchor=dict(pid=100,members={})
        values={('gpu','client','video'):100}
        def observe():
            with patch('intel_media.Path.iterdir',return_value=iter([Path('/proc/100')])),patch('intel_media.counters',return_value=dict(values)):
                return scanner.observe({100:anchor},lambda pid:self.nodes.get(pid),lambda pid:anchor)[0]
        self.assertEqual(observe(),set())
        values[('gpu','client','video')]=150;self.assertEqual(observe(),{100})
        values[('gpu','client','video')]=90;self.assertEqual(observe(),set())
        values[('gpu','client','video')]=140;self.assertEqual(observe(),set())
        self.nodes[100]['start']='999'
        values[('gpu','client','video')]=200;self.assertEqual(observe(),set())


if __name__=='__main__':unittest.main()
