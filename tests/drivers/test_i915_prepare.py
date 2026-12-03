"""Overlay preflight checks with isolated file fixtures, without building a driver."""
import hashlib
import json
from pathlib import Path
import runpy
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
prepare = runpy.run_path(str(ROOT/'components/drivers/i915/prepare.py'))['prepare']


class I915OverlayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)/'linux'
        self.driver = self.root/'drivers/gpu/drm/i915'
        self.driver.mkdir(parents=True)
        (self.root/'Makefile').write_text('VERSION = 7\nPATCHLEVEL = 3\nSUBLEVEL = 6\n')
        (self.driver/'driver.c').write_text('original\n')
        self.overlays = Path(self.temp.name)/'overlays';self.overlays.mkdir()
        (self.overlays/'driver.c').write_text('modified\n')
        (self.overlays/'private.h').write_text('private\n')
        digest = lambda value: hashlib.sha256(value.encode()).hexdigest()
        self.record = dict(kernel_version='7.3.6',files={
            'driver.c':dict(before_sha256=digest('original\n'),sha256=digest('modified\n'),source='overrides'),
            'private.h':dict(before_sha256=None,sha256=digest('private\n'),source='overrides')})

    def apply(self):
        prepare(self.root,self.overlays,self.record,self.overlays)

    def test_conflicting_new_file_does_not_overwrite_any_source(self):
        (self.driver/'private.h').write_text('user changes\n')
        with self.assertRaises(ValueError):self.apply()
        self.assertEqual((self.driver/'driver.c').read_text(),'original\n')
        self.assertFalse((self.root/'optimux-i915-port.json').exists())

    def test_changed_overlay_is_rejected_before_source_changes(self):
        (self.overlays/'private.h').write_text('unexpected\n')
        with self.assertRaises(ValueError):self.apply()
        self.assertEqual((self.driver/'driver.c').read_text(),'original\n')

    def test_unsupported_kernel_is_rejected(self):
        (self.root/'Makefile').write_text('VERSION = 7\nPATCHLEVEL = 3\nSUBLEVEL = 7\n')
        with self.assertRaises(ValueError):self.apply()
        self.assertEqual((self.driver/'driver.c').read_text(),'original\n')

    def test_symlink_target_is_rejected(self):
        (self.driver/'private.h').symlink_to(self.overlays/'private.h')
        with self.assertRaises(ValueError):self.apply()
        self.assertEqual((self.driver/'driver.c').read_text(),'original\n')

    def test_preparation_changes_only_module_files_and_records_no_build(self):
        original = (self.root/'Makefile').read_bytes()
        self.apply()
        self.assertEqual((self.root/'Makefile').read_bytes(),original)
        receipt = json.loads((self.root/'optimux-i915-port.json').read_text())
        self.assertFalse(receipt['kernel_image_built'])
        self.assertFalse(receipt['installed'])
        with self.assertRaises(ValueError):self.apply()
