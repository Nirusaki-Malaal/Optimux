import hashlib
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "components/compositors/niri"))
import install as install_niri
import build as niri_ci


class InstallerTests(unittest.TestCase):
    def setUp(self):
        host=patch.object(install_niri.platform,'freedesktop_os_release',return_value={'ID':'arch'})
        host.start();self.addCleanup(host.stop)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        # Small payload exercises archive/activation contracts, not compositor execution.
        self.data = b'fixture compositor payload\n'
        self.manifest = dict(schema=1, id='niri-test', arch='x86_64', distribution='archlinux',
            files={'bin/niri':dict(sha256=hashlib.sha256(self.data).hexdigest(),
                                  size=len(self.data), mode=0o755)})

    def archive(self, extra=None, corrupt=False):
        archive = self.root / 'component.tar.gz'
        with tarfile.open(archive, 'w:gz') as tar:
            for name, data, mode in [
                    ('niri-test/manifest.json', json.dumps(self.manifest).encode(), 0o644),
                    ('niri-test/bin/niri', b'corrupt' if corrupt else self.data, 0o755)]:
                item = tarfile.TarInfo(name)
                item.mode = mode
                item.size = len(data)
                tar.addfile(item, io.BytesIO(data))
            if extra:
                tar.addfile(extra)
        return archive

    def test_install_and_repeat_preserve_live_fallback(self):
        archive = self.archive()
        prefix = self.root / 'install'
        result = install_niri.install(archive, prefix)
        self.assertEqual(Path(result['binary']).read_bytes(), self.data)
        self.assertFalse((prefix / 'current').exists())
        result = install_niri.install(archive, prefix, activate=True)
        self.assertTrue((prefix / 'current').is_symlink())
        self.assertFalse(result['running_session_changed'])
        self.assertFalse(result['kernel_compiled'])

    def test_local_rpm_build_installs_on_its_build_host(self):
        self.manifest['distribution']='nobara'
        with patch.object(install_niri.platform,'freedesktop_os_release',return_value={'ID':'nobara'}):
            result=install_niri.install(self.archive(),self.root/'install')
        self.assertTrue(Path(result['binary']).is_file())

    def test_prebuilt_target_is_not_mislabeled_portable(self):
        with patch.object(install_niri.platform,'freedesktop_os_release',return_value={'ID':'nobara'}):
            with self.assertRaisesRegex(ValueError,'Unsupported component target'):
                install_niri.install(self.archive(),self.root/'install')

    def test_wrong_download_hash(self):
        with self.assertRaisesRegex(ValueError, 'Archive checksum'):
            install_niri.install(self.archive(), self.root / 'install', '0'*64)
        self.assertFalse((self.root / 'install').exists())

    def test_corrupt_payload_cannot_replace_selected_release(self):
        prefix = self.root / 'install'
        install_niri.install(self.archive(), prefix, activate=True)
        old = (prefix / 'current').readlink()
        with self.assertRaises(ValueError):
            install_niri.install(self.archive(corrupt=True), prefix, activate=True)
        self.assertEqual((prefix / 'current').readlink(), old)
        self.assertEqual((prefix / 'current/bin/niri').read_bytes(), self.data)

    def test_traversal_and_symlink_rejected(self):
        for name, kind in [('niri-test/../../escape', tarfile.REGTYPE),
                           ('niri-test/link', tarfile.SYMTYPE)]:
            with self.subTest(name=name):
                entry = tarfile.TarInfo(name)
                entry.type = kind
                entry.linkname = '/etc/passwd'
                with self.assertRaises((ValueError, KeyError)):
                    install_niri.install(self.archive(entry), self.root / 'install')
                self.assertFalse((self.root / 'escape').exists())
                self.assertFalse((self.root / 'install/releases/niri-test').exists())

    def test_existing_release_modification_is_detected(self):
        prefix = self.root / 'install'
        archive = self.archive()
        result = install_niri.install(archive, prefix)
        Path(result['binary']).write_bytes(b'changed')
        with self.assertRaises(ValueError):
            install_niri.install(archive, prefix, activate=True)
        self.assertFalse((prefix / 'current').exists())

    def test_recipe_hashes_validate(self):
        self.assertFalse(niri_ci.recipe()['build']['kernel_build'])


if __name__ == '__main__':
    unittest.main()
