"""Exercise checkout packaging and installation without GPU or desktop changes."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'installer'))
import backend
import source


class SourceTests(unittest.TestCase):
    def test_source_failure_never_falls_back_to_a_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            prefix=Path(tmp)
            with patch.object(backend,'inspect',return_value={'supported':True,'runtime':'/runtime','compositor':{'id':'niri'}}), \
                 patch.object(source,'prepare',side_effect=RuntimeError('compiler failed')), \
                 patch.object(backend.dependencies,'packages',return_value=[]), \
                 patch.object(backend,'fetch') as fetch:
                with self.assertRaisesRegex(RuntimeError,'compiler failed'):
                    backend.install_source(['control'],prefix,lambda *_:None)
                fetch.assert_not_called()
                self.assertFalse((prefix/'control/current').exists())

    def test_missing_runtime_blocks_compositor_before_build(self):
        with patch.object(backend,'inspect',return_value={'supported':True,'runtime':None,'compositor':{'id':'niri'}}), \
             patch.object(backend.dependencies,'packages',return_value=[]),patch.object(source,'prepare') as build, \
             patch.object(backend.modules,'inspect',return_value={'available':False,'issues':['Missing runtime'],'packages':[]}):
            with self.assertRaisesRegex(RuntimeError,'runtime'):
                backend.install_source(['niri'],Path('/unused'),lambda *_:None)
            build.assert_not_called()

    def test_changed_contents_change_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);f=root/'components/policy/service.py';f.parent.mkdir(parents=True)
            f.write_text('first');before=source.snapshot(root)
            f.write_text('second');self.assertNotEqual(before,source.snapshot(root))

    def test_modular_checkout_bundle_installs_current_policy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);gui=root/'gui';gui.write_bytes(b'prebuilt GUI fixture')
            x11=root/'x11';x11.write_bytes(b'prebuilt X11 helper fixture')
            nvml=root/'nvml';nvml.mkdir();(nvml/'pynvml.py').write_text('# NVML fixture\n')
            bundle=source.prepare(ROOT,root/'cache',lambda *_:None,gui=gui,x11=x11,nvml=nvml)
            manifest=json.loads((bundle/'manifest.json').read_text())
            self.assertIn('-git.',manifest['version'])
            self.assertFalse(manifest['automatic_switching_enabled_on_install'])
            import subprocess
            prefix=root/'installed'
            script = ('import sys,json;from pathlib import Path;'
                'sys.path.insert(0,sys.argv[1]);import installer;'
                'b=Path(sys.argv[1]);m=json.loads((b/"manifest.json").read_text());'
                'installer.install(b,Path(sys.argv[2]),m["default_components"],"/runtime","none",check_host=False)')
            result=subprocess.run([sys.executable,'-c',script,str(bundle),str(prefix)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            installed=prefix/'current'
            self.assertEqual((installed/'policy/service.py').read_bytes(),(ROOT/'components/policy/service.py').read_bytes())
            self.assertEqual((installed/'bin/optimus-control-gui').read_bytes(),gui.read_bytes())
            receipt=json.loads((installed/'receipt.json').read_text())
            self.assertEqual(receipt['version'],manifest['version'])
            self.assertEqual(source.prepare(ROOT,root/'cache',lambda *_:None,gui=gui,x11=x11,nvml=nvml),bundle)


if __name__=='__main__':unittest.main()
