"""Real PTY entry-point smoke tests. No installation is selected."""
import errno
import fcntl
import os
from pathlib import Path
import pty
import select
import struct
import subprocess
import sys
import tempfile
import termios
import time
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'installer'))
import backend


class TerminalModeTests(unittest.TestCase):
    def run_terminal(self,term,rows=24,cols=80,extra_env=None):
        master,slave=pty.openpty();fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack('HHHH',rows,cols,0,0))
        env=dict(os.environ,TERM=term,**(extra_env or {}));data=b''
        try:
            process=subprocess.Popen([sys.executable,str(ROOT/'installer/cli.py')],stdin=slave,stdout=slave,stderr=slave,env=env)
            os.close(slave);slave=None;deadline=time.monotonic()+8;sent=False
            while time.monotonic()<deadline:
                if select.select([master],[],[],.1)[0]:
                    try:block=os.read(master,65536)
                    except OSError as error:
                        if error.errno==errno.EIO:break
                        raise
                    data+=block
                    if not sent and any(marker in data for marker in [b'OPTIMUX',b'Resize the terminal',b'No changes made']):os.write(master,b'q\n');sent=True
                if process.poll() is not None:break
            try:
                process.wait(timeout=max(.1,deadline-time.monotonic()))
            except subprocess.TimeoutExpired:
                process.kill();process.wait()
                self.fail('Installer did not exit in the PTY: '+data.decode(errors='replace'))
            self.assertIn(process.wait(),(0,1),data.decode(errors='replace'))
            self.assertNotIn(b'Traceback',data)
            return data
        finally:
            os.close(master)
            if slave is not None:os.close(slave)
    def test_dumb_terminal_uses_text_menu(self):
        self.assertIn(b'text mode',self.run_terminal('dumb'))
    def test_unknown_terminfo_falls_back_instead_of_crashing(self):
        self.assertIn(b'text mode',self.run_terminal('optimux-missing-terminal'))
    def test_small_terminal_can_exit_cleanly(self):
        self.run_terminal('xterm',rows=2,cols=20)
    def test_invalid_locale_does_not_abort(self):
        self.run_terminal('dumb',extra_env={'LC_ALL':'optimux_invalid_locale'})
    def test_check_works_without_curses(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder)/'curses.py').write_text("raise ImportError('not installed')\n")
            result=subprocess.run([sys.executable,str(ROOT/'installer/cli.py'),'--check'],env=dict(os.environ,PYTHONPATH=folder),capture_output=True,text=True,timeout=8)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertIn('changes_running_session',result.stdout)
    def test_simultaneous_installers_cannot_modify_the_same_prefix(self):
        with tempfile.TemporaryDirectory() as folder:
            prefix=Path(folder);fd=os.open(prefix/'.install.lock',os.O_WRONLY|os.O_CREAT,0o600);fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            try:
                with patch.object(backend,'inspect',return_value=dict(supported=True,runtime='/fixture')),patch.object(backend,'_install') as install:
                    with self.assertRaisesRegex(RuntimeError,'Another Optimux'):backend.install(['niri'],prefix,lambda *_:None)
                    install.assert_not_called()
            finally:os.close(fd)


if __name__=='__main__':unittest.main()
