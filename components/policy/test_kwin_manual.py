"""Protocol and process-lock tests with D-Bus fixtures, not hardware switching tests."""
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from adapters import kwin,kwin_manual as manual


class KWinManualTests(unittest.TestCase):
    def test_software_adoption_never_sends_a_visibility_confirmation(self):
        states=[dict(busy=True,confirmation_required=True,pending_transaction='12',pending_operation='8'),
                dict(busy=False,route='nvidia',native=True,phase='idle')]
        with patch.object(kwin,'identity',return_value={'owner':1}),patch.object(kwin,'query',side_effect=states),patch.object(manual,'call',return_value=dict(busy=True)) as call,patch.object(manual.time,'sleep'):
            result=manual.pump('nvidia',{'owner':1},None)
        call.assert_called_once_with('adopted','12','8')
        self.assertEqual(result['route'],'nvidia')

    def test_changed_compositor_cannot_receive_old_ticket(self):
        with patch.object(kwin,'identity',return_value={'owner':2}),patch.object(manual,'call') as call:
            with self.assertRaisesRegex(RuntimeError,'changed'):manual.pump('nvidia',{'owner':1},None)
            call.assert_not_called()

    def test_duplicate_actor_is_rejected_by_the_kernel_file_lock(self):
        import fcntl
        with tempfile.TemporaryDirectory() as folder,patch.object(manual,'lock_path',return_value=Path(folder)/'lock'):
            self.assertFalse(manual.busy())
            with manual.lock_path().open('a') as actor:
                fcntl.flock(actor,fcntl.LOCK_EX|fcntl.LOCK_NB)
                self.assertTrue(manual.busy())
            self.assertFalse(manual.busy())

    def test_failed_preparation_already_on_source_never_submits_a_switch(self):
        with patch.object(kwin,'identity',return_value={'owner':1}),patch.object(kwin,'query',return_value=dict(route='intel',native=True,phase='unbound',busy=False)),patch.object(manual,'call') as call:
            self.assertTrue(manual.restore('intel',{'owner':1},None))
            call.assert_not_called()

    def test_incomplete_roundtrip_probe_cannot_submit_a_mux_switch(self):
        state=dict(manual_api=2,experimental_enabled=True,busy=False,controller_ready=True,
                   session_active=True,native=True,phase='unbound',route='intel',bound=False)
        with tempfile.TemporaryDirectory() as folder,patch.object(manual,'lock_path',return_value=Path(folder)/'lock'),patch.object(manual,'display_mask',return_value=8192),patch.object(kwin,'identity',return_value={}),patch.object(kwin,'query',return_value=state),patch.object(kwin,'display_status',return_value={}),patch.object(manual,'call',return_value=dict(admission_ready=True,roundtrip_completed=False,snapshots_clearable=False,preflight_error='incomplete copy')) as call,patch.object(manual,'restore',return_value=True):
            self.assertEqual(manual.switch('nvidia',Path(folder)/'log'),1)
            call.assert_called_once_with('probeRoundtrip')

    def test_unsettled_error_is_not_success(self):
        with patch.object(kwin,'identity',return_value={}),patch.object(kwin,'query',return_value=dict(busy=False,route='nvidia',native=False,phase='display-error',error='no live frame')):
            with self.assertRaisesRegex(RuntimeError,'no live frame'):manual.pump('nvidia',{},None)


if __name__=='__main__':unittest.main()
