import os
import subprocess
import stat
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'components/policy'))
from adapters import niri_session


class SessionEnvironmentTests(unittest.TestCase):
    def environment(self, system_libraries):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'run').mkdir()
            settings = dict(runtime=str(root/'runtime'), backend='niri', shell='none')
            env = dict(XDG_RUNTIME_DIR=str(root/'run'), LD_LIBRARY_PATH='/old/gpu/lib',
                       GBM_BACKENDS_PATH='/old/gpu/gbm', __EGL_VENDOR_LIBRARY_FILENAMES='/old/gpu/vendor.json')
            with patch.dict(os.environ, env, clear=True), patch.object(niri_session.runpy, 'run_path',
                    return_value={'verify': lambda: {'use_system_graphics_libraries': system_libraries}}), \
                    patch.object(niri_session.os, 'execve') as execute:
                niri_session.start(root, settings)
                return execute.call_args.args[2]

    def test_stock_runtime_clears_legacy_graphics_overrides(self):
        env = self.environment(True)
        for name in ('LD_LIBRARY_PATH','GBM_BACKENDS_PATH','__EGL_VENDOR_LIBRARY_FILENAMES'):
            self.assertNotIn(name, env)

    def test_isolated_runtime_keeps_its_matching_graphics_libraries(self):
        env = self.environment(False)
        self.assertTrue(env['LD_LIBRARY_PATH'].endswith('/runtime/package-root/usr/lib'))
        self.assertTrue(env['GBM_BACKENDS_PATH'].endswith('/runtime/gbm'))
        self.assertIn('/runtime/package-root/usr/share/glvnd/', env['__EGL_VENDOR_LIBRARY_FILENAMES'])


class SessionLogTests(unittest.TestCase):
    def test_compositor_output_survives_replaced_sddm_log(self):
        with tempfile.TemporaryDirectory() as directory:
            script = ROOT / 'tools/system/session.py'
            command = ('import runpy,sys; '
                       f"runpy.run_path({str(script)!r})['retain_session_log'](); "
                       "print('resume-monitor-output',flush=True); "
                       "print('resume-error-output',file=sys.stderr,flush=True)")
            result = subprocess.run([sys.executable, '-c', command],
                                    env=dict(os.environ, XDG_STATE_HOME=directory),
                                    capture_output=True, text=True, check=True)
            logs = list((Path(directory) / 'optimux/sessions').glob('*.log'))
            self.assertEqual(len(logs), 1)
            content = logs[0].read_text()
            self.assertIn('resume-monitor-output', content)
            self.assertIn('resume-error-output', content)
            self.assertEqual(stat.S_IMODE(logs[0].stat().st_mode), 0o600)
            self.assertEqual(result.stdout, '')
            self.assertEqual(result.stderr, '')


if __name__ == '__main__':
    unittest.main()
