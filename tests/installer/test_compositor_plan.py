"""Selection and failure ordering. These tests do not switch or suspend a GPU."""
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
import json
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'installer'))
import backend
import compositors


def system(name='niri',runtime='/runtime',version=None):
    return dict(supported=True,runtime=runtime,compositor=dict(id=name,version=version,session='wayland'))


def module_state(available=True):
    return dict(available=available,issues=[] if available else ['Unsupported module recipe'],packages=[],
                kernel='7.3.6-arch1-2',nvidia='620.85.02',profile='/profile.json')


@contextmanager
def available(available=True):
    with patch.object(backend.modules,'inspect',return_value=module_state(available)), \
         patch.object(backend.dependencies,'packages',return_value=[]):yield


class DetectionTests(unittest.TestCase):
    def test_real_mixed_desktop_prefers_session_identity(self):
        env={'XDG_CURRENT_DESKTOP':'niri:KDE','XDG_SESSION_DESKTOP':'niri','XDG_SESSION_TYPE':'wayland'}
        self.assertEqual(compositors.detect(env)['id'],'niri')

    def test_plasma_selects_kwin_and_installed_package_version(self):
        query=lambda *a,**kw:SimpleNamespace(returncode=0,stdout='kwin 1:6.8.3-2\n')
        result=compositors.detect({'DESKTOP_SESSION':'plasma','XDG_SESSION_TYPE':'wayland'},query)
        self.assertEqual((result['id'],result['version']),('kwin','6.8.3'))

    def test_tty_never_defaults_to_niri(self):
        result=compositors.detect({'XDG_SESSION_TYPE':'tty'})
        self.assertIsNone(result['id'])
        with self.assertRaises(ValueError):compositors.resolve('auto',result)
        self.assertEqual(compositors.resolve('kwin',result),'kwin')

    def test_mixed_unidentified_session_is_ambiguous(self):
        self.assertIsNone(compositors.detect({'XDG_CURRENT_DESKTOP':'KDE:niri'})['id'])


class PlanTests(unittest.TestCase):
    def test_kde_does_not_download_old_niri_only_control(self):
        with available():result=backend.plan(['control'],system=system('kwin',version='6.8.4'))
        self.assertTrue(result['blockers'])
        self.assertIn('--source','; '.join(result['blockers']))

    def test_source_kwin_chooses_reviewed_matching_tag(self):
        with available():result=backend.plan(['compositor'],source=True,system=system('kwin',version='6.8.3'))
        self.assertFalse(result['blockers'])
        self.assertEqual(result['selected'],['compositor','control'])
        record,_,steps=compositors.commands(ROOT,Path('/cache'),'kwin','6.8.3')
        self.assertEqual(record['tag'],'v6.8.3')
        self.assertIn('v6.8.3',steps[1])
        self.assertIn('-DKWIN_BUILD_OPTIMUX_HANDOFF=ON',steps[2])

    def test_unknown_kwin_version_is_rejected(self):
        with available():result=backend.plan(['compositor'],source=True,system=system('kwin',version='99.1.0'))
        self.assertIn('no reviewed recipe','; '.join(result['blockers']))

    def test_fresh_install_includes_modules_and_compositor(self):
        with available():result=backend.plan(['control'],source=True,system=system(runtime=None))
        self.assertFalse(result['blockers'])
        self.assertEqual(result['selected'],['compositor','control','modules'])
        self.assertTrue(result['full_machine_install_supported'])

    def test_unsupported_module_recipe_blocks_every_fresh_step(self):
        with available(False),patch.object(backend,'inspect',return_value=system(runtime=None)),patch('source.prepare') as build:
            with self.assertRaisesRegex(RuntimeError,'Unsupported module recipe'):
                backend.install_selection(['all'],Path('/unused'),lambda *_:None,source=True)
            build.assert_not_called()

    def test_modules_only_does_not_select_gui(self):
        with available():result=backend.plan(['modules'],source=True,system=system(runtime=None))
        self.assertEqual(result['selected'],['modules'])

    def test_explicit_conflicting_compositors_rejected(self):
        with self.assertRaises(ValueError):backend.plan(['kwin','niri'],source=True,system=system())
        with self.assertRaises(ValueError):backend.plan(['niri'],compositor='kwin',system=system())

    def test_configured_bundles_do_not_reactivate_another_desktop(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);bundle=root/'bundle';bundle.mkdir()
            (bundle/'manifest.json').write_text(json.dumps({'version':'test','components':{}}))
            a=backend.configured_bundle(bundle,root/'cache','niri','/r1','none')
            b=backend.configured_bundle(bundle,root/'cache','kwin','/r1','none')
            c=backend.configured_bundle(bundle,root/'cache','niri','/r2','none')
            self.assertEqual(len({a,b,c}),3)
            self.assertEqual(json.loads((b/'manifest.json').read_text())['default_backend'],'kwin')

    def test_cache_keys_include_matching_kwin_base(self):
        _,first,_=compositors.commands(ROOT,Path('/cache'),'kwin','6.8.3')
        _,second,_=compositors.commands(ROOT,Path('/cache'),'kwin','6.8.4')
        self.assertNotEqual(first,second)


if __name__=='__main__':unittest.main()
