import copy
import unittest
import os
from pathlib import Path
import tempfile
from unittest.mock import patch
from engine import Engine,Timing
from adapters import load


class ComponentsTests(unittest.TestCase):
    def test_policy_accepts_endpoint_roles_without_intel_names(self):
        e=Engine(Timing(promote=1,residence=0))
        sample=dict(route='amd-igpu',route_roles=dict(integrated='amd-igpu',discrete='discrete-1'),
                    gpu_labels={'amd-igpu':'AMD','discrete-1':'Dedicated GPU'},generation='fixture',ac=True,demands=['fixture.game'])
        e.decide(sample,'auto',0)
        result=e.decide(sample,'auto',2)
        self.assertEqual(result['recommendation'],'discrete-1')
        sample.update(route='discrete-1',demands=[])
        e.decide(sample,'auto',3)
        for now in range(4,21):result=e.decide(sample,'auto',now)
        self.assertEqual(result['recommendation'],'amd-igpu')
    def test_invalid_endpoint_roles_inhibit_switching(self):
        for roles in ({},{'integrated':'same','discrete':'same'}):
            r=Engine().decide(dict(route='same',route_roles=roles,generation='fixture',ac=True,demands=['game']),'auto',0)
            self.assertEqual(r['state'],'inhibited');self.assertIsNone(r['recommendation'])
    def test_only_implemented_adapters_are_selectable(self):
        self.assertEqual(load('niri').BACKEND_ID,'niri')
        self.assertEqual(load('kwin').BACKEND_ID,'kwin')
        for name in ('mutter','../../invalid'):
            with self.assertRaises(RuntimeError):load(name)
    def test_session_launch_preserves_config_and_sets_install_paths(self):
        from adapters import niri_session
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'release';runtime=Path(d)/'run';runtime.mkdir()
            config=Path(d)/'config/niri/config.kdl';config.parent.mkdir(parents=True);config.write_text('// fixture\n')
            settings=dict(runtime='@release/runtime',backend='niri',shell='none',telemetry='intel-nvidia')
            with patch.dict(os.environ,XDG_RUNTIME_DIR=str(runtime),XDG_CONFIG_HOME=str(config.parents[1])),patch.object(niri_session.runpy,'run_path',return_value={'verify':lambda:{'use_system_graphics_libraries':False}}),patch.object(niri_session.os,'execve',side_effect=RuntimeError('intercept')) as execute:
                with self.assertRaisesRegex(RuntimeError,'intercept'):niri_session.start(root,settings)
            binary,args,env=execute.call_args.args
            self.assertEqual(env['OPTIMUS_CONTROL_ROOT'],str(root))
            self.assertEqual(env['OPTIMUS_MANUAL_RUNTIME'],str(root/'runtime'))
            self.assertEqual(env['OPTIMUS_TELEMETRY_PROFILE'],'intel-nvidia')
            self.assertEqual(config.read_text(),'// fixture\n')
            self.assertIn('spawn-at-startup',(runtime/'optimus-control/session.kdl').read_text())


if __name__=='__main__':unittest.main()
