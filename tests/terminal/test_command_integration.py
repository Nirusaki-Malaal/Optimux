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


class SessionEntryMigrationTests(unittest.TestCase):
    def test_local_and_configured_session_directories_are_repaired(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prefix = root/'control'
            helper = prefix/'current/libexec/system-session'
            helper.parent.mkdir(parents=True)
            helper.write_text('#!/bin/sh\nprintf session-ok\n')
            helper.chmod(0o755)
            config = root/'etc/sddm.conf.d/40-optimux.conf'
            config.parent.mkdir(parents=True)
            config.write_text('[Wayland]\nSessionDir=/opt/custom-sessions\n')
            for directory in ('usr/share/wayland-sessions', 'usr/local/share/wayland-sessions', 'opt/custom-sessions'):
                entry = root/directory/'niri.desktop'
                entry.parent.mkdir(parents=True)
                entry.write_text('[Desktop Entry]\nExec=/usr/local/bin/optimux-session\nType=Application\n')
            changed = integrate.migrate_session_entries(prefix, root)
            self.assertEqual(len(changed), 3)
            self.assertTrue((root/'usr/lib/optimux/session').is_file())
            for path in changed:
                self.assertIn('Exec=/usr/lib/optimux/session', Path(path).read_text())
            self.assertEqual(integrate.migrate_session_entries(prefix, root), [])

    def test_missing_helper_keeps_entries_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            entry = root/'usr/local/share/wayland-sessions/niri.desktop'
            entry.parent.mkdir(parents=True)
            old = '[Desktop Entry]\nExec=/usr/local/bin/optimux-session\n'
            entry.write_text(old)
            with self.assertRaisesRegex(ValueError, 'Missing private'):
                integrate.migrate_session_entries(root/'control', root)
            self.assertEqual(entry.read_text(), old)
