import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('capture',Path(__file__).resolve().parents[2]/'components/diagnostics/sleep/capture.py')
capture=importlib.util.module_from_spec(spec)
spec.loader.exec_module(capture)

class CaptureTests(unittest.TestCase):
    def test_console_ioctls_are_readonly_and_closed(self):
        def ioctl(fd,op,buf):
            self.assertIn(op,(0x5601,0x4B3B))
        with patch.object(capture.Path,'read_text',return_value='tty2'), patch.object(capture.os,'open',return_value=42) as opened, patch.object(capture.os,'close') as closed, patch.object(capture.fcntl,'ioctl',side_effect=ioctl):
            state=capture.console_state()
        self.assertEqual(opened.call_count,3)
        self.assertEqual(closed.call_count,3)
        for args in opened.call_args_list:
            self.assertEqual(args.args[1],os.O_RDONLY|os.O_NOCTTY|os.O_NONBLOCK)
        self.assertEqual(state['tty2']['vt_mode'],0)

    def test_ioctl_failure_closes_fd(self):
        with patch.object(capture.Path,'read_text',return_value='tty2'), patch.object(capture.os,'open',return_value=42), patch.object(capture.os,'close') as closed, patch.object(capture.fcntl,'ioctl',side_effect=PermissionError('denied')):
            state=capture.console_state()
        self.assertEqual(closed.call_count,3)
        self.assertIn('error',state['tty2'])

    def test_console_survives_interrupted_task_scan(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(capture,'console_state',return_value={'active':'tty2'}),patch.object(capture,'task_stacks',side_effect=RuntimeError('interrupted')):
                with self.assertRaises(RuntimeError): capture.snapshot(Path(folder),'entry')
            self.assertEqual(json.loads((Path(folder)/'entry-console.json').read_text())['console']['active'],'tty2')
            self.assertFalse((Path(folder)/'entry.json').exists())

    def test_signal_masks_are_preserved(self):
        with tempfile.TemporaryDirectory() as folder:
            proc=Path(folder); task=proc/'11/task/11'; task.mkdir(parents=True)
            for name,value in {'status':'State:\tS (sleeping)\nSigPnd:\t0002\nShdPnd:\t0000\nSigBlk:\t0010\n','stack':'vt_waitactive\n','comm':'systemd-sleep\n','wchan':'vt_waitactive'}.items(): (task/name).write_text(value)
            rows=capture.task_stacks(proc)
            self.assertEqual(rows[0]['signals'],{'SigPnd':'0002','ShdPnd':'0000','SigBlk':'0010'})

if __name__=='__main__': unittest.main(verbosity=2)
