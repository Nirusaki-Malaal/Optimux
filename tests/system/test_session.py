import os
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


if __name__ == '__main__':
    unittest.main()
