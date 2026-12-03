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
from workloads import Workloads, valid_probe


class WorkloadTests(unittest.TestCase):
    def setUp(self):
        self.nodes={100:dict(start='10',ppid=1),101:dict(start='11',ppid=100)}
        def process(pid):
            if pid not in self.nodes:raise ProcessLookupError(pid)
            return self.nodes[pid]
        self.w=Workloads(process)
        self.sample=dict(state='ok',processes={})
        self.w.probe=lambda now:self.sample
        self.windows=[dict(app_id='mpv',pid=100,layout=dict(tile_pos_in_workspace_view=[0,0]))]

    def graphics(self,**kw):
        self.sample['processes']={'101':dict(start='11',graphics=True,sm_percent=0,decoder_percent=0,**kw)}

    def test_video_and_graphics_pressure_do_not_promote_common_players(self):
        self.graphics()
        self.sample['processes']['101'].update(sm_percent=100,decoder_percent=100)
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,XDG_RUNTIME_DIR=d):
            (Path(d)/'optimus-media-100.json').write_text(json.dumps(dict(pid=100,start='10',updated_at=time.time(),playing=True,width=7680,height=4320)))
            for app in ('firefox','mpv','haruna','vlc','unselected-renderer'):
                self.windows[0]['app_id']=app
                self.assertEqual(self.w.observe(self.windows,10)['demands'],[],app)

    def test_decoder_child_is_attributed_to_window(self):
        self.graphics();self.sample['processes']['101']['decoder_percent']=20
        self.assertEqual(self.w.observe(self.windows,10)['demands'],[])

    def test_graphics_context_alone_does_not_trigger(self):
        self.graphics()
        self.assertEqual(self.w.observe(self.windows,10)['demands'],[])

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

    def test_unselected_high_graphics_utilization_does_not_trigger(self):
        self.graphics();self.sample['processes']['101']['sm_percent']=30
        self.assertEqual(self.w.observe(self.windows,10)['demands'],[])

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

    def test_media_cannot_create_a_sticky_lease(self):
        self.graphics();self.sample['processes']['101']['decoder_percent']=20
        self.w.observe(self.windows,10)
        self.sample=dict(state='unknown',processes={})
        r=self.w.observe([],1000)
        self.assertFalse(r['unknown']);self.assertEqual(r['demands'],[])
        self.sample=dict(state='ok',processes={})
        self.assertEqual(self.w.observe([],1001)['demands'],[])

    def test_nvml_schema_rejects_malformed_samples(self):
        good=dict(state='ok',processes={'101':dict(start='11',graphics=True,sm_percent=50,decoder_percent=None)})
        self.assertEqual(valid_probe(good),good)
        for value in ([],{},dict(state='ok',processes={'1':None}),dict(state='ok',processes={'x':{}})):
            with self.assertRaises(ValueError):valid_probe(value)
        for field,value in (('start',11),('graphics',1),('sm_percent',True),('sm_percent',101),('decoder_percent',-1),('decoder_percent','5')):
            bad=json.loads(json.dumps(good));bad['processes']['101'][field]=value
            with self.assertRaises(ValueError):valid_probe(bad)


if __name__=='__main__':unittest.main()
