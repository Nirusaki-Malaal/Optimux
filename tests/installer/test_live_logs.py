"""Run real child processes to verify output arrives before they exit."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'installer'))
import source
import cli


class LiveLogTests(unittest.TestCase):
    def test_lines_arrive_before_exit_and_stderr_is_saved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);ack=root/'ack';log=root/'build.log';events=[]
            script=('import pathlib,sys,time; print("first",flush=True); '
                    'p=pathlib.Path(sys.argv[1]); deadline=time.monotonic()+3\n'
                    'while not p.exists() and time.monotonic()<deadline: time.sleep(.01)\n'
                    'assert p.exists(), "output was buffered until exit"\n'
                    'print("second",file=sys.stderr,flush=True)')
            def notify(stage,line):
                if stage=='log':
                    events.append(line)
                    if line=='first':ack.touch()
            source.run([sys.executable,'-c',script,str(ack)],log,notify)
            self.assertEqual(events,['first','second'])
            self.assertEqual(log.read_text(),'first\nsecond\n')

    def test_failure_streams_output_and_keeps_log_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            log=Path(tmp)/'failed.log';events=[]
            with self.assertRaisesRegex(RuntimeError,'failed.log'):
                source.run([sys.executable,'-c','print("failed step"); raise SystemExit(3)'],log,
                           lambda stage,line:events.append((stage,line)))
            self.assertIn(('log','failed step'),events)
            self.assertIn('failed step',log.read_text())

    def test_terminal_rows_remove_escapes_and_wrap(self):
        self.assertEqual(cli.log_rows(['\x1b[31mabcdef\x1b[0m',''],3),['abc','def',''])
