"""Shared workload qualification with process and GPU telemetry doubles."""
from copy import deepcopy
from types import SimpleNamespace
import unittest
from observations import WorkloadTracker, window_is_visible


class SharedObservationTests(unittest.TestCase):
    def tracker(self):
        state = {'ticks': 0, 'start': '123'}
        def process(pid):
            return dict(pid=pid, start=state['start'], ppid=1, exe='/fixture-game')
        def evidence(pid):
            state['ticks'] += 1
            return {('fixture-pci', 'client', 'engine'): state['ticks']}
        general = SimpleNamespace(observe=lambda windows: dict(
            demands=[], verified_pids=set(), qualified_pids=set(), unknown=False,
            details=[], telemetry='ok'))
        return WorkloadTracker(process, evidence, general), state

    def test_kwin_and_niri_visibility_produce_the_same_leases(self):
        observations = []
        for visibility in ({'visible': True}, {'layout': {'tile_pos_in_workspace_view': [0, 0]}}):
            tracker, _ = self.tracker()
            window = dict(app_id='fixture.game', pid=42, **visibility)
            rules = [dict(app_id='fixture.game', enabled=True)]
            first = tracker.observe_workloads([window], rules)
            self.assertTrue(first['unknown_workload'])
            self.assertEqual(first['demands'], [])
            second = tracker.observe_workloads([window], rules)
            self.assertFalse(second['unknown_workload'])
            self.assertEqual(second['demands'], ['fixture.game'])
            observations.append(second)
            hidden = dict(window, visible=False)
            self.assertEqual(tracker.observe_workloads([hidden], rules)['demands'], ['fixture.game'])
        self.assertEqual(observations[0], observations[1])

    def test_explicit_hidden_state_overrides_legacy_layout(self):
        tracker, _ = self.tracker()
        window = dict(app_id='fixture.game', pid=42, visible=False,
                      layout={'tile_pos_in_workspace_view': [0, 0]})
        rules = [dict(app_id='fixture.game')]
        tracker.observe_workloads([window], rules)
        self.assertTrue(tracker.observe_workloads([window], rules)['unknown_workload'])
        self.assertFalse(window_is_visible(dict(visible='true')))

    def test_explicitly_selected_player_remains_a_valid_app_rule(self):
        tracker, _ = self.tracker()
        window = dict(app_id='vlc', pid=42, visible=True)
        self.assertEqual(tracker.observe_workloads([window], [])['demands'], [])
        tracker.observe_workloads([window], [dict(app_id='vlc')])
        self.assertEqual(tracker.observe_workloads([window], [dict(app_id='vlc')])['demands'], ['vlc'])
        self.assertEqual(tracker.observe_workloads([window], [])['demands'], [])

    def test_reused_pid_cannot_inherit_a_renderer_lease(self):
        tracker, state = self.tracker()
        window = dict(app_id='fixture.game', pid=42, visible=True)
        rules = [dict(app_id='fixture.game')]
        tracker.observe_workloads([window], rules)
        self.assertEqual(tracker.observe_workloads([window], rules)['demands'], ['fixture.game'])
        state['start'] = '456'
        changed = tracker.observe_workloads([window], rules)
        self.assertEqual(changed['demands'], [])
        self.assertTrue(changed['unknown_workload'])
