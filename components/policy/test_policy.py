import unittest
from engine import Engine,Timing

class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.e=Engine(Timing(promote=2,demote=15,residence=60,backoff=120,max_gap=4))
        self.s=dict(route='intel',generation='g1',ac=True,inhibitors=[],demands=[],unknown_workload=False)
    def tick(self,t):return self.e.decide(self.s,'auto',t)
    def advance(self,end,start=0):
        for t in range(start,end+1): result=self.tick(t)
        return result
    def test_profile_promotes_only_after_dwell_and_residence(self):
        self.s['demands']=['game'];self.assertIsNone(self.advance(59)['recommendation'])
        self.assertEqual(self.tick(60)['recommendation'],'nvidia')
    def test_alt_tab_does_not_remove_a_live_lease(self):
        self.s.update(route='nvidia',demands=['game'])
        self.assertEqual(self.advance(100)['state'],'stable')
    def test_last_game_return_and_new_game_cancels(self):
        self.s.update(route='nvidia',demands=['game1','game2']);self.advance(70)
        self.s['demands']=['game2'];self.assertEqual(self.tick(71)['state'],'stable')
        self.s['demands']=[];self.assertIsNone(self.advance(85,72)['recommendation'])
        self.s['demands']=['game3'];self.assertEqual(self.tick(86)['state'],'stable')
        self.s['demands']=[];self.assertIsNone(self.advance(101,87)['recommendation'])
        self.assertEqual(self.tick(102)['recommendation'],'intel')
    def test_unknown_renderer_and_capture_never_mean_idle(self):
        self.s.update(route='nvidia',unknown_workload=True)
        self.assertEqual(self.advance(100)['state'],'unknown')
        self.s.update(unknown_workload=False,inhibitors=['capture'])
        self.assertEqual(self.tick(101)['state'],'inhibited')
    def test_battery_holds_active_game_but_prevents_promotion(self):
        self.s.update(ac=False,demands=['game']);self.assertEqual(self.advance(100)['state'],'battery')
        self.s['route']='nvidia';self.assertEqual(self.tick(101)['state'],'stable')
    def test_gap_and_inhibitor_reset_dwell(self):
        self.s['route']='nvidia';self.advance(70)
        self.assertIsNone(self.tick(90)['recommendation'])
        self.assertEqual(self.tick(90)['countdown_seconds'],15)
        self.s['inhibitors']=['locked'];self.tick(91);self.s['inhibitors']=[]
        self.assertEqual(self.tick(92)['countdown_seconds'],15)
    def test_manual_override_clears_candidate(self):
        self.s['demands']=['game'];self.advance(59)
        self.assertEqual(self.e.decide(self.s,'manual',60)['state'],'manual')
        self.assertIsNone(self.tick(61)['recommendation']);self.assertEqual(self.tick(61)['countdown_seconds'],2)
    def test_manual_nvidia_to_auto_explains_idle_return_without_bypassing_residence(self):
        self.s['route']='nvidia'
        self.e.decide(self.s,'manual',0)
        result=self.e.decide(self.s,'auto',1)
        self.assertEqual(result['desired_route'],'intel')
        self.assertEqual(result['countdown_seconds'],59)
        self.assertIn('returning to Intel',result['reason'])
        self.assertIn('minimum GPU residence',result['reason'])
        self.assertIsNone(result['recommendation'])
    def test_old_manual_route_still_requires_idle_confirmation_on_auto(self):
        self.s['route']='nvidia'
        for now in range(80):self.e.decide(self.s,'manual',now)
        result=self.tick(80)
        self.assertEqual(result['desired_route'],'intel')
        self.assertEqual(result['countdown_seconds'],15)
        self.assertIn('idle confirmation',result['reason'])
        for now in range(81,95):self.assertIsNone(self.tick(now)['recommendation'])
        self.assertEqual(self.tick(95)['recommendation'],'intel')
    def test_failure_backoff_and_circuit_breaker(self):
        self.e.finish(False,0);self.assertEqual(self.tick(1)['state'],'inhibited')
        self.e.finish(False,130);self.assertTrue(self.e.latched)
        self.assertEqual(self.tick(500)['state'],'inhibited')
    def test_generation_change_resets_residence(self):
        self.s['demands']=['game'];self.advance(60);self.s['generation']='g2'
        self.assertIsNone(self.tick(61)['recommendation']);self.assertEqual(self.tick(61)['countdown_seconds'],60)


class CommissioningTests(unittest.TestCase):
    def reports(self):
        identity=dict(boot_id='boot',pid=42,kernel='test-kernel',niri_sha256='hash')
        reports=[dict(result='physical_manual_route_confirmed',physical_handoff_claimed=True,
                      operator_confirmed_visible_frame=True,operator_confirmed_live_input=True,
                      boot_id_before='boot',boot_id_after='boot',compositor_pid_before=42,
                      compositor_pid_after=42,kernel='test-kernel',target=target) for target in ('intel','nvidia')]
        return identity,reports
    def test_software_only_or_missing_direction_is_not_commissioning(self):
        from executor import validate_reports
        identity,reports=self.reports()
        validate_reports(reports,identity)
        reports[0]['physical_handoff_claimed']=False
        with self.assertRaises(ValueError):validate_reports(reports,identity)
        identity,reports=self.reports();reports[1]['target']='intel'
        with self.assertRaises(ValueError):validate_reports(reports,identity)
    def test_old_boot_or_compositor_is_rejected(self):
        from executor import validate_reports
        for field,bad in [('boot_id_after','other'),('compositor_pid_after',43),('kernel','other')]:
            identity,reports=self.reports();reports[0][field]=bad
            with self.assertRaises(ValueError):validate_reports(reports,identity)

if __name__=='__main__':unittest.main()
