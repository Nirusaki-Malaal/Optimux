import importlib.util
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'installer'))
import source
import compositors
spec=importlib.util.spec_from_file_location('niri_build_space',ROOT/'components/compositors/niri/build.py')
niri=importlib.util.module_from_spec(spec);spec.loader.exec_module(niri)

class BuildSpaceTests(unittest.TestCase):
    def test_low_space_reports_target_before_building(self):
        with patch.object(source.shutil,'disk_usage',return_value=SimpleNamespace(free=100)):
            with self.assertRaisesRegex(RuntimeError,'Not enough disk space.*GiB'):
                source.require_space(Path('/tmp/nonexistent-optimux-build/target'),6)

    def test_sufficient_space_is_accepted(self):
        with patch.object(source.shutil,'disk_usage',return_value=SimpleNamespace(free=10*1024**3)):
            source.require_space(Path('/tmp'),6)

    def test_installer_build_does_not_run_ci_test_suite(self):
        _,_,steps=compositors.commands(ROOT,Path('/cache'),'niri')
        self.assertIn('--skip-tests',steps[-1])
        with tempfile.TemporaryDirectory() as tmp:
            calls=[]
            def command(args,*a,**kw):
                calls.append(args)
                return 'rustc fixture' if args[0]=='rustc' else None
            with patch.object(niri,'recipe',return_value={'id':'test'}),patch.object(niri,'verify_sources',return_value={}),                  patch.object(niri,'sha',return_value='hash'),patch.object(niri,'command',side_effect=command):
                niri.build(Path(tmp),run_tests=False)
            self.assertFalse(any('test' in cmd for cmd in calls))
            self.assertTrue(any(cmd[:2]==['cargo','build'] for cmd in calls))
            self.assertIn('"tests": []',(Path(tmp)/'build.json').read_text())
