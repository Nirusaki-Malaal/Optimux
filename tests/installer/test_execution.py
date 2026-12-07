"""Assert transaction ordering with process doubles; no host package/module writes."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'installer'))
import backend
import source


class ExecutionTests(unittest.TestCase):
    def exercise(self,fail=False,only_modules=False):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);bundle=root/'bundle';bundle.mkdir();(bundle/'manifest.json').write_text(json.dumps({'version':'test','components':{}}))
            selected=['modules'] if only_modules else ['control','compositor','modules']
            proposed=dict(selected=selected,blockers=[],requires_privilege=True,dependency_packages=[],compositor='niri',
                system={'runtime':None,'compositor':{'id':'niri'}},module_plan={'kernel':'7.3.6-test','nvidia':'620.85.02','profile':'/profile'})
            events=[]
            def run(command,*a):
                if '--check-profile' in command:events.append('profile')
                elif '--linux-archive' in command:
                    events.append('dkms')
                    if fail:raise RuntimeError('DKMS failed')
            def build(*a,**kw):events.append('gui-build');return bundle
            def compositor_build(*a,**kw):events.append('compositor-build');return {}
            def compositor_install(*a,**kw):events.append('compositor-install');return {'runtime':'/runtime'}
            original=Path.read_text
            def read(path,*a,**kw):
                if str(path)=='/var/lib/optimux/dkms/install-result.json':return json.dumps({'kernel':'7.3.6-test','nvidia':'620.85.02','modules_installed':True})
                return original(path,*a,**kw)
            with patch.object(backend.os,'geteuid',return_value=0),patch.object(source,'run',side_effect=run),patch.object(source,'require_space'), \
                 patch.object(source,'prepare',side_effect=build) as gui,patch.object(backend.modules,'linux_archive',return_value=root/'linux'), \
                 patch.object(backend.compositors,'prepare',side_effect=compositor_build), \
                 patch.object(backend.compositors,'install',side_effect=compositor_install), \
                 patch.object(backend.compositors,'register_niri',side_effect=lambda *a:events.append('session')), \
                 patch.object(backend.Path,'read_text',read),patch.dict(os.environ,{'XDG_CONFIG_HOME':str(root/'config')}), \
                 patch.object(backend.subprocess,'run',side_effect=lambda *a,**kw:(events.append('control-install') or SimpleNamespace(returncode=0))):
                if fail:
                    with self.assertRaisesRegex(RuntimeError,'DKMS failed'):
                        backend.install_source(selected,root/'prefix',lambda *_:None,False,proposed=proposed)
                    self.assertNotIn('compositor-install',events);self.assertNotIn('control-install',events)
                else:
                    result=backend.install_source(selected,root/'prefix',lambda *_:None,False,proposed=proposed)
                    self.assertIn('reboot',' '.join(result).lower())
                    if only_modules:gui.assert_not_called();self.assertNotIn('control-install',events)
                    else:
                        self.assertLess(events.index('gui-build'),events.index('dkms'))
                        self.assertLess(events.index('compositor-build'),events.index('dkms'))
                        self.assertLess(events.index('dkms'),events.index('compositor-install'))
                        self.assertLess(events.index('control-install'),events.index('session'))
    def test_complete_source_install_order(self):self.exercise()
    def test_module_failure_stops_compositor_and_control_activation(self):self.exercise(fail=True)
    def test_modules_only_does_not_build_or_install_gui(self):self.exercise(only_modules=True)


if __name__=='__main__':unittest.main()
