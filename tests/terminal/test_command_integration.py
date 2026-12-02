import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'components/packaging'))
import integrate


class CommandIntegrationTests(unittest.TestCase):
    def test_upgrade_retires_only_managed_public_aliases(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/'root'
            prefix = Path(tmp)/'control'
            (prefix/'releases/test').mkdir(parents=True)
            (prefix/'current').symlink_to('releases/test')
            local = root/'usr/local/bin'
            local.mkdir(parents=True)
            for name in ('optimus-control', 'optimus-policy'):
                (local/name).symlink_to(prefix/'current/bin'/name)
            result = integrate.desktop(prefix, root)
            self.assertEqual(result['commands'], ['optimux'])
            self.assertFalse((local/'optimus-control').is_symlink())
            self.assertFalse((local/'optimus-policy').is_symlink())
            self.assertEqual((local/'optimux').readlink(), prefix/'current/bin/optimux')
            integrate.desktop(prefix, root)
            entry = root/'usr/share/applications/dev.optimus.Control.desktop'
            entry.write_text(entry.read_text().replace(json.dumps(str(prefix/'current/bin/optimux'))+' gui', json.dumps(str(prefix/'current/bin/optimus-control'))))
            integrate.desktop(prefix, root)
            self.assertIn(' gui\n', entry.read_text())

    def test_unrelated_alias_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/'root'
            local = root/'usr/local/bin'
            local.mkdir(parents=True)
            (local/'optimus-control').symlink_to('/some/other/tool')
            integrate.desktop(Path(tmp)/'control', root)
            self.assertEqual((local/'optimus-control').readlink(), Path('/some/other/tool'))
