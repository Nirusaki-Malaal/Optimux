"""Recovery decision tests with compositor calls replaced, without GPU access."""
from pathlib import Path
import runpy
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.function = runpy.run_path(str(ROOT/'tools/boot/manual-stack/runtime/bin/switch-test'))['automatic_recover']
        self.namespace = self.function.__globals__
        self.report = dict(source_route='nvidia', submission_attempted=True, switch_transaction=2)
        self.status = dict(phase='idle', route='nvidia', transaction=2, operation=12)
        self.request = Mock(return_value=self.status)
        self.verify = Mock()
        self.actor = Mock()
        self.rollback = Mock()
        self.shell = Mock()
        patcher = patch.dict(self.namespace, request=self.request, verify_source_restored=self.verify,
                             run=self.actor, recover_frame=self.rollback, migrate_shell_renderer=self.shell)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_held_hardware_is_never_force_switched(self):
        self.status.update(phase='held', route='unknown')
        self.assertFalse(self.function(self.report))
        self.assertEqual(self.report['automatic_recovery']['state'], 'blocked_by_kernel')
        self.actor.assert_not_called()
        self.rollback.assert_not_called()
        self.verify.assert_not_called()

    def test_pre_submission_failure_does_not_touch_hardware(self):
        self.report['submission_attempted'] = False
        self.assertFalse(self.function(self.report))
        self.request.assert_not_called()

    def test_kernel_restored_source_requires_verification(self):
        self.assertTrue(self.function(self.report))
        self.verify.assert_called_once_with(self.report, 'nvidia', self.status)
        self.actor.assert_not_called()
        self.assertFalse(self.report['physical_handoff_claimed'])
        self.assertFalse(self.report['automatic_recovery']['physical_image_verified'])

    def test_stale_settled_transaction_does_not_start_return(self):
        self.status.update(route='intel', transaction=3)
        self.assertFalse(self.function(self.report))
        self.actor.assert_not_called()
        self.rollback.assert_not_called()

    def test_stale_presentation_transaction_is_not_rejected(self):
        self.status.update(phase='awaiting-visible-frame-confirmation', route='intel', transaction=3)
        self.assertFalse(self.function(self.report))
        self.rollback.assert_not_called()

    def test_settled_wrong_route_has_only_one_nonrecursive_return(self):
        target = dict(self.status, route='intel')
        self.request.side_effect = [target, self.status]
        self.assertTrue(self.function(self.report))
        self.actor.assert_called_once_with('nvidia', self.report['recovery_transition'], allow_recovery=False)
        self.assertFalse(self.function(self.report))
        self.assertEqual(self.actor.call_count, 1)

    def test_failed_return_does_not_retry(self):
        self.status['route'] = 'intel'
        self.actor.side_effect = RuntimeError('driver held')
        self.assertFalse(self.function(self.report))
        self.assertFalse(self.function(self.report))
        self.assertEqual(self.actor.call_count, 1)
        self.assertEqual(self.report['automatic_recovery']['state'], 'recovery_failed')

    def test_mismatched_rendering_never_claims_recovery(self):
        self.verify.side_effect = RuntimeError('Original native renderer was not restored')
        self.assertFalse(self.function(self.report))
        self.assertNotEqual(self.report.get('result'), 'switch_failed_source_restored')
        self.shell.assert_not_called()

    def test_pending_operation_is_not_force_switched(self):
        self.status.update(phase='switching', route='unknown')
        self.assertFalse(self.function(self.report))
        self.actor.assert_not_called()
        self.rollback.assert_not_called()

    def test_matching_presentation_uses_guarded_rejection(self):
        pending = dict(self.status, phase='awaiting-visible-frame-confirmation', route='intel')
        self.request.side_effect = [pending, self.status]
        self.assertTrue(self.function(self.report))
        self.rollback.assert_called_once_with(self.report, pending, 'nvidia')
        self.actor.assert_not_called()


if __name__ == '__main__':
    unittest.main()
