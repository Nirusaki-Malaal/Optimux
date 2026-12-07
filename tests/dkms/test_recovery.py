"""Boot-file recovery against a disposable filesystem, not the host boot partition."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('dkms_install',ROOT/'components/packaging/dkms/install.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)


class RecoveryTests(unittest.TestCase):
    def test_failed_install_restores_boot_files_links_and_removes_added_modules(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'root';root.mkdir()
            image=root/'boot/initramfs-linux.img';image.parent.mkdir();image.write_bytes(b'known boot image')
            old=root/'usr/lib/modules/test/updates/dkms/i915.ko';old.parent.mkdir(parents=True);old.write_bytes(b'original i915')
            link=root/'opt/optimux/system';link.parent.mkdir(parents=True);link.symlink_to('dkms/old')
            journal=module.Recovery('test',Path(tmp)/'backup',root);journal.save()
            image.write_bytes(b'failed boot image');old.write_bytes(b'new module')
            link.unlink();link.symlink_to('dkms/new')
            added=old.with_name('drm_handoff.ko');added.write_bytes(b'new coordinator')
            config=root/'etc/dkms/nvidia.conf';config.parent.mkdir(parents=True);config.write_text('new override')
            journal.restore()
            self.assertEqual(image.read_bytes(),b'known boot image')
            self.assertEqual(old.read_bytes(),b'original i915')
            self.assertEqual(str(link.readlink()),'dkms/old')
            self.assertFalse(added.exists());self.assertFalse(config.exists())

    def test_source_identity_ignores_python_cache_and_changes_with_recipe(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);p=root/'components/packaging/dkms/install.py';p.parent.mkdir(parents=True);p.write_text('first')
            identity=module.source_identity(root)
            cache=p.parent/'__pycache__';cache.mkdir();(cache/'install.pyc').write_bytes(b'cache')
            self.assertEqual(module.source_identity(root),identity)
            p.write_text('second');self.assertNotEqual(module.source_identity(root),identity)

    def test_unreviewed_kernel_rejected_before_driver_or_firmware(self):
        with patch.object(module.os,'geteuid',return_value=0):
            with self.assertRaisesRegex(ValueError,'kernel source recipe'):
                module.preflight(Path('/unused'),'99.0.1-test',Path('/profile'))


if __name__=='__main__':unittest.main()
