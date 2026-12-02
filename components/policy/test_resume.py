"""Resume recovery with real actor locks and mocked compositor IPC."""
from copy import deepcopy
import fcntl
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from adapters import niri
from service import PolicyService, ResumeMonitor
import service


class ResumeBindingTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.ticket = dict(phase='idle', route='intel', error='kernel recovered to intel after error -19', transaction=11, operation=0)
        self.commands = []
        self.changed_ticket = False
        self.queries = 0
        self.panel = dict(route='intel', phase='idle', native=True, error=self.ticket['error'],
                          output='eDP-1', resolution='1920 × 1200', refresh='165 Hz', scale='125%')
        def query(command):
            self.commands.append(command)
            if command == 'panel-switch-status':
                self.queries += 1
                result = deepcopy(self.ticket)
                if self.changed_ticket and self.queries > 1:
                    result['transaction'] += 1
                return result
            if command == 'panel-switch-unbind':
                self.ticket.update(phase='unbound', route='unknown', error=None)
                self.panel.update(phase='unbound', error=None)
                return deepcopy(self.ticket)
            raise AssertionError('Unexpected GPU command: '+command)
        for patcher in (patch.object(niri, 'NIRI', str(self.root/'runtime/bin/niri')),
                        patch.object(niri, 'query', side_effect=query),
                        patch.object(niri, 'display_status', side_effect=lambda: deepcopy(self.panel))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def refresh(self, force=False):
        return niri.refresh_idle_binding(force, self.root)

    def test_actual_retired_error_releases_binding_without_route_change(self):
        self.assertEqual(self.refresh()['state'], 'refreshed')
        self.assertEqual(self.commands.count('panel-switch-unbind'), 1)
        self.assertEqual(self.panel['route'], 'intel')
        self.assertEqual(self.panel['refresh'], '165 Hz')
        self.assertNotIn('panel-switch', self.commands)

    def test_resume_proactively_releases_idle_binding_before_first_failed_switch(self):
        self.ticket['error'] = None
        self.panel['error'] = None
        self.assertEqual(self.refresh(True)['state'], 'refreshed')

    def test_healthy_binding_is_untouched_between_resumes(self):
        self.ticket['error'] = None
        self.assertEqual(self.refresh()['state'], 'unchanged')
        self.assertNotIn('panel-switch-unbind', self.commands)

    def test_held_pending_and_unknown_route_are_never_reset(self):
        for phase in ('held', 'switching', 'awaiting-visible-frame-confirmation'):
            self.ticket['phase'] = phase
            self.assertEqual(self.refresh(True)['state'], 'deferred')
        self.assertNotIn('panel-switch-unbind', self.commands)

    def test_unrelated_error_is_not_cleared(self):
        self.ticket['error'] = 'kernel recovered to intel after error -131'
        self.assertEqual(self.refresh(True)['state'], 'deferred')
        self.assertNotIn('panel-switch-unbind', self.commands)

    def test_nvidia_and_cross_gpu_routes_are_not_unbound(self):
        self.panel['route'] = 'nvidia'
        self.assertEqual(self.refresh(True)['state'], 'deferred')
        self.panel.update(route='intel', native=False)
        self.assertEqual(self.refresh(True)['state'], 'deferred')
        self.assertNotIn('panel-switch-unbind', self.commands)

    def test_running_actor_keeps_lock_and_cannot_be_reset(self):
        with (self.root/'dmux-manual-switch.lock').open('a') as actor:
            fcntl.flock(actor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertEqual(self.refresh(True)['state'], 'busy')
            self.assertEqual(self.refresh(True)['state'], 'busy')
        self.assertNotIn('panel-switch-unbind', self.commands)

    def test_transaction_change_blocks_unbind(self):
        self.changed_ticket = True
        self.assertEqual(self.refresh()['state'], 'deferred')
        self.assertNotIn('panel-switch-unbind', self.commands)

    def test_compositor_resume_capability_preserves_reauthorized_binding(self):
        self.ticket['error'] = None
        with patch.object(Path, 'read_text', return_value='{"resume_reauthorization":true}'):
            self.assertEqual(self.refresh(True)['state'], 'reauthorized')
        self.assertNotIn('panel-switch-unbind', self.commands)

    def test_already_unbound_route_needs_no_ioctl(self):
        self.ticket.update(phase='unbound', route='unknown', error=None)
        self.panel.update(phase='unbound', error=None)
        self.assertEqual(self.refresh(True)['state'], 'unbound')
        self.assertNotIn('panel-switch-unbind', self.commands)


class ResumeMonitorTests(unittest.TestCase):
    def test_sleep_offset_jump_is_detected_once(self):
        with patch.object(ResumeMonitor, 'offset', side_effect=[0, 0.01, 12, 12.01]):
            monitor = ResumeMonitor()
            self.assertFalse(monitor.resumed())
            self.assertTrue(monitor.resumed())
            self.assertFalse(monitor.resumed())

    def policy(self):
        policy = PolicyService.__new__(PolicyService)
        policy.lock = threading.RLock()
        policy.engine = Mock()
        policy.resume_monitor = Mock()
        policy.resume_monitor.resumed.side_effect = [True, False]
        policy.resume_pending = False
        policy.busy = False
        return policy

    def test_pending_resume_retries_only_after_actor_finishes(self):
        policy = self.policy()
        with patch.object(service.adapter, 'refresh_idle_binding', side_effect=[{'state':'busy'}, {'state':'refreshed'}]) as refresh:
            policy.maintain_session()
            self.assertTrue(policy.resume_pending)
            policy.maintain_session()
            self.assertFalse(policy.resume_pending)
            self.assertEqual(refresh.call_args_list[0].kwargs, {'after_resume':True})
            self.assertEqual(refresh.call_args_list[1].kwargs, {'after_resume':True})

    def test_service_does_not_recover_during_automatic_handoff(self):
        policy = self.policy()
        policy.busy = True
        with patch.object(service.adapter, 'refresh_idle_binding') as refresh:
            policy.maintain_session()
            refresh.assert_not_called()
            self.assertTrue(policy.resume_pending)


if __name__ == '__main__':
    unittest.main()
