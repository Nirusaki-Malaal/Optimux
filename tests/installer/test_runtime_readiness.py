"""Admission uses sysfs notes, never device nodes."""
import importlib.util
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

POLICY=Path(__file__).resolve().parents[2]/'components/policy'
sys.path.insert(0,str(POLICY))
spec=importlib.util.spec_from_file_location('installer_runtime_readiness',POLICY/'runtime.py')
runtime=importlib.util.module_from_spec(spec);spec.loader.exec_module(runtime)

class RuntimeReadinessTests(unittest.TestCase):
    def test_staged_modules_require_matching_loaded_notes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);bundle=root/'runtime';bundle.mkdir()
            (bundle/'manifest.json').write_text(json.dumps({'kernel':runtime.os.uname().release,
                'kernel_modules':{'nvidia-drm':{'elf_build_id':'01020304'}}}))
            self.assertIn('Reboot required',runtime.installation_problem(bundle,root))
            note=root/'sys/module/nvidia_drm/notes/.note.gnu.build-id'
            note.parent.mkdir(parents=True);note.write_bytes(struct.pack('<III',4,4,3)+b'GNU\0'+bytes.fromhex('01020304'))
            self.assertIsNone(runtime.installation_problem(bundle,root))
            note.write_bytes(b'bad')
            self.assertIn('Reboot required',runtime.installation_problem(bundle,root))

    def test_wrong_kernel_requires_reboot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'manifest.json').write_text(json.dumps({'kernel':'other','kernel_modules':{'i915':{}}}))
            self.assertIn('Reboot',runtime.installation_problem(root,root))
