"""Portable boot commands and recovery files, not physical boot validation."""
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]

def load(name,path):
    spec=importlib.util.spec_from_file_location(name,ROOT/path)
    value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value);return value

class HostBootTests(unittest.TestCase):
    def test_dracut_extractor_is_used_explicitly(self):
        audit=load('dracut_audit','components/kernel/handoff/stock-kernel/audit_initramfs.py')
        with tempfile.TemporaryDirectory() as tmp:
            image=Path(tmp)/'image';image.write_bytes(b'image fixture')
            with patch.object(audit.subprocess,'run') as run:
                result=audit.audit_image(image,'test',extractor='dracut')
            self.assertEqual(run.call_args.args[0],['lsinitrd','--unpack',str(image)])
            self.assertFalse(result['passed'])

    def test_recovery_restores_versioned_dracut_image(self):
        install=load('dracut_recovery','components/packaging/dkms/install.py')
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'root';image=root/'boot/initramfs-7.3.6-200.nobara.fc44.x86_64.img'
            image.parent.mkdir(parents=True);image.write_bytes(b'working image')
            journal=install.Recovery('7.3.6-200.nobara.fc44.x86_64',Path(tmp)/'backup',root)
            journal.save();image.write_bytes(b'bad build');journal.restore()
            self.assertEqual(image.read_bytes(),b'working image')

    def test_unknown_boot_tool_never_runs_rebuild(self):
        host=load('host_boot','components/packaging/host_support.py')
        with patch.object(host.subprocess,'run') as run:
            with self.assertRaises(ValueError):host.rebuild('test',run=run,tool='unknown')
            run.assert_not_called()
