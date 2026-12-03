"""Runtime unit override isolation; no session is launched by these tests."""
import importlib.util
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

spec=importlib.util.spec_from_file_location('kwin_session',Path(__file__).resolve().parents[3]/'components/compositors/kwin/session.py')
session=importlib.util.module_from_spec(spec);spec.loader.exec_module(session)


class SessionTests(unittest.TestCase):
    def test_cancellation_before_startup_restores_override(self):
        handlers = {}
        def activate(*args):
            handlers[session.signal.SIGTERM](session.signal.SIGTERM,None)
        with patch.dict(session.os.environ,XDG_RUNTIME_DIR='/fixture'), patch.object(session.sys,'argv',['session']), patch.object(session.signal,'signal',side_effect=lambda number,handler:handlers.update({number:handler})), patch.object(session,'activate',side_effect=activate), patch.object(session,'cleanup') as cleanup, patch.object(session.subprocess,'Popen') as process:
            self.assertEqual(session.main(),128+session.signal.SIGTERM)
            cleanup.assert_called_once()
            process.assert_not_called()

    def test_active_desktop_is_never_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);run=Mock(return_value=SimpleNamespace(returncode=0))
            with self.assertRaises(RuntimeError):session.activate(Path('/opt/fixture'),root,run)
            self.assertEqual(list(root.iterdir()),[])

    def test_override_is_scoped_to_runtime_and_restored(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);prefix=Path('/opt/fixture');run=Mock(return_value=SimpleNamespace(returncode=3))
            session.activate(prefix,root,run)
            path=root/'systemd/user/plasma-kwin_wayland.service.d/90-optimux-test.conf'
            text=path.read_text()
            self.assertIn('/opt/fixture/bin/kwin_wayland_wrapper',text)
            self.assertIn('ExecStopPost=',text)
            self.assertIn('KWIN_OPTIMUX_MANUAL_TEST=1',text)
            session.cleanup(prefix,root,run)
            self.assertFalse(path.exists())

    def test_unrelated_override_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);prefix=Path('/opt/fixture');run=Mock(return_value=SimpleNamespace(returncode=3))
            path=root/'systemd/user/plasma-kwin_wayland.service.d/90-optimux-test.conf'
            path.parent.mkdir(parents=True);path.write_text('user configuration')
            with self.assertRaises(RuntimeError):session.activate(prefix,root,run)
            session.cleanup(prefix,root,run)
            self.assertEqual(path.read_text(),'user configuration')


if __name__=='__main__':unittest.main()
