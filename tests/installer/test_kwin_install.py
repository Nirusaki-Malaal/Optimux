"""Private KWin deployment into a disposable sysroot, with loader/process doubles."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('kwin_install',ROOT/'components/compositors/kwin/install.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)


class KWinInstallTests(unittest.TestCase):
    def setup_tree(self,root):
        stage=root/'stage';(stage/'bin').mkdir(parents=True);(stage/'lib').mkdir()
        for name in ('kwin_wayland','kwin_wayland_wrapper'):(stage/'bin'/name).write_bytes(b'executable fixture')
        (stage/'lib/libkwin.so.6').write_bytes(b'library fixture')
        prefix=root/'system/opt/optimux/compositors/kwin/test'
        return stage,prefix

    def test_reinstall_verifies_payload_and_reselects_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);stage,prefix=self.setup_tree(root)
            def output(command,**kw):return str(prefix/'lib/libkwin.so.6') if command[0]=='ldd' else 'KWin 6.8.4'
            with patch.object(module.os,'geteuid',return_value=0),patch.object(module.subprocess,'run'),patch.object(module.subprocess,'check_output',side_effect=output):
                module.install(stage,prefix,root/'system');module.install(stage,prefix,root/'system')
                (prefix/'lib/libkwin.so.6').write_bytes(b'changed')
                with self.assertRaisesRegex(ValueError,'changed'):module.install(stage,prefix,root/'system')
            entry=root/'system/usr/local/share/wayland-sessions/plasma-optimux.desktop'
            self.assertIn('X-Optimux-Managed=true',entry.read_text())

    def test_loader_failure_removes_candidate_and_preserves_old_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);stage,prefix=self.setup_tree(root)
            entry=root/'system/usr/local/share/wayland-sessions/plasma-optimux.desktop';entry.parent.mkdir(parents=True);entry.write_text('X-Optimux-Managed=true\nold session\n')
            with patch.object(module.os,'geteuid',return_value=0),patch.object(module.subprocess,'run'),patch.object(module.subprocess,'check_output',return_value='not found'):
                with self.assertRaises(ValueError):module.install(stage,prefix,root/'system')
            self.assertFalse(prefix.exists());self.assertIn('old session',entry.read_text())


if __name__=='__main__':unittest.main()
