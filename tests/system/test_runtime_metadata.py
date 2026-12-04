"""Boot/desktop metadata consistency tests using filesystem fixtures."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('runtime_metadata',ROOT/'components/kernel/handoff/stock-kernel/runtime_metadata.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)


class RuntimeMetadataTests(unittest.TestCase):
    def prepare(self,root):
        runtime=root/'runtime';(runtime/'bin').mkdir(parents=True)
        (runtime/'bin/niri').write_bytes(b'compositor fixture')
        digest=hashlib.sha256((runtime/'bin/niri').read_bytes()).hexdigest()
        record=dict(sha256='module fixture digest',elf_build_id='new-control-id')
        parent=dict(kernel='test-kernel',modules=dict(drm_handoff_control=record),niri_sha256=digest)
        (root/'manifest.json').write_text(json.dumps(parent))
        (runtime/'manifest.json').write_text(json.dumps(dict(kernel='test-kernel',kernel_modules={},niri_sha256=digest)))
        stack=dict(kernel='test-kernel',modules=dict(drm_handoff_control=dict(record)))
        (runtime/'stack-manifest.json').write_text(json.dumps(stack))
        return stack

    def test_matching_boot_and_desktop_pins_pass(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);self.prepare(root)
            self.assertTrue(module.validate_runtime(root))

    def test_old_coordinator_pin_blocks_install_before_boot_selection(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);stack=self.prepare(root)
            stack['modules']['drm_handoff_control']['elf_build_id']='old-control-id'
            (root/'runtime/stack-manifest.json').write_text(json.dumps(stack))
            with self.assertRaisesRegex(ValueError,'drm_handoff_control'):module.validate_runtime(root)

    def test_missing_desktop_module_pin_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);stack=self.prepare(root);stack['modules']={}
            (root/'runtime/stack-manifest.json').write_text(json.dumps(stack))
            with self.assertRaisesRegex(ValueError,'drm_handoff_control'):module.validate_runtime(root)


if __name__=='__main__':unittest.main()
