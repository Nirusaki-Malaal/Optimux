"""Frontend interlocks, failure isolation and power reporting. No GPU switches."""
import importlib.util
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'components/policy'))
import terminal
from power_status import status


class TerminalTests(unittest.TestCase):
    def test_auto_and_pending_reboot_disable_gpu_choices(self):
        snapshot = dict(display={'available_targets': ['nvidia']}, policy={'mode': 'auto'}, power={})
        self.assertFalse(terminal.enabled('nvidia', snapshot))
        snapshot['policy']['mode'] = 'manual'
        self.assertTrue(terminal.enabled('nvidia', snapshot))
        snapshot['power']['reboot_required'] = True
        self.assertFalse(terminal.enabled('nvidia', snapshot))
        self.assertTrue(terminal.enabled('logs', snapshot))
        self.assertFalse(terminal.enabled('manual', snapshot, working=True))

    def test_switch_rejects_auto_without_starting_helper(self):
        backend = terminal.Backend(ROOT)
        with patch.object(backend, 'policy', return_value={'mode': 'auto'}), patch.object(terminal.subprocess, 'run') as run:
            with self.assertRaisesRegex(RuntimeError, 'Manual'):
                backend.switch('nvidia')
        run.assert_not_called()

    def test_busy_switch_is_rejected(self):
        backend = terminal.Backend(ROOT)
        with patch.object(backend, 'policy', return_value={'mode': 'manual', 'busy': True}), patch.object(terminal.subprocess, 'run') as run:
            with self.assertRaisesRegex(RuntimeError, 'already running'):
                backend.switch('intel')
        run.assert_not_called()

    def test_auto_cannot_start_with_pending_driver_reboot(self):
        backend = terminal.Backend(ROOT)
        with patch.object(terminal, 'power_status', return_value={'reboot_required': True}), patch.object(backend, 'policy') as policy:
            with self.assertRaisesRegex(RuntimeError, 'Reboot'):
                backend.mode('auto')
        policy.assert_not_called()

    def test_session_dispatch_does_not_connect_to_an_existing_compositor(self):
        with patch.dict(terminal.os.environ, {'OPTIMUS_CONTROL_ROOT': '/fixture'}), patch.object(terminal.os, 'execv', side_effect=SystemExit(0)) as execute, patch.object(terminal.Backend, 'connect') as connect:
            with self.assertRaises(SystemExit):
                terminal.main(['session'])
        self.assertEqual(execute.call_args.args[1][-1], '/fixture/libexec/system-session')
        connect.assert_not_called()

    def test_power_diagnostics_survive_backend_disconnect(self):
        backend = terminal.Backend(ROOT)
        with patch.object(backend, 'connect', side_effect=RuntimeError('disconnected')), patch.object(terminal, 'power_status', return_value={'devices': []}):
            value = backend.snapshot()
        self.assertEqual(value['power'], {'devices': []})
        self.assertEqual(len(value['errors']), 2)

    def test_build_id_reports_pending_reboot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root/'opt/optimux/system/manifest.json'
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({'modules': {'nvidia': {'elf_build_id': 'abcd'}}}))
            note = root/'sys/module/nvidia/notes/.note.gnu.build-id'
            note.parent.mkdir(parents=True)
            note.write_bytes(struct.pack('<III', 4, 2, 3)+b'GNU\0'+bytes.fromhex('1234'))
            self.assertTrue(status(root)['reboot_required'])
            note.write_bytes(struct.pack('<III', 4, 2, 3)+b'GNU\0'+bytes.fromhex('abcd'))
            self.assertFalse(status(root)['reboot_required'])

    def test_activity_includes_the_latest_two_desktop_sessions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            logs = root/'optimux/sessions'
            logs.mkdir(parents=True)
            for index in range(3):
                path = logs/f'boot-{index}.log'
                path.write_text(f'panel resume stage {index}')
                terminal.os.utime(path, (index+1, index+1))
            with patch.dict(terminal.os.environ, {'XDG_STATE_HOME': tmp}):
                result = terminal.Backend(ROOT).logs()
            self.assertEqual(len(result), 2)
            self.assertTrue(any('boot-2.log' in path for path in result))
            self.assertFalse(any('boot-0.log' in path for path in result))

    def test_modeset_update_requires_reboot_even_if_core_driver_is_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root/'opt/optimux/system/manifest.json'
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({'modules': {'nvidia': {'elf_build_id': 'abcd'}, 'nvidia-drm': {'elf_build_id': '5678'}}}))
            for module, value in [('nvidia', 'abcd'), ('nvidia_drm', '1234')]:
                note = root/f'sys/module/{module}/notes/.note.gnu.build-id'
                note.parent.mkdir(parents=True)
                note.write_bytes(struct.pack('<III', 4, 2, 3)+b'GNU\0'+bytes.fromhex(value))
            value = status(root)
            self.assertTrue(value['reboot_required'])
            self.assertEqual(value['pending_modules'], ['nvidia-drm'])

    def test_missing_build_id_is_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(status(Path(tmp))['reboot_required'])


if __name__ == '__main__':
    unittest.main()
