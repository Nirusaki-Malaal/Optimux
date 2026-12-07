"""Module package selection with explicit package/filesystem doubles."""
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'installer'))
import modules


class ModulePlanTests(unittest.TestCase):
    def test_new_unsupported_nvidia_is_not_silently_patched(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);headers=root/'usr/lib/modules/7.3.6-test/build';headers.mkdir(parents=True);(headers/'Makefile').write_text('headers')
            query=lambda *a,**kw:SimpleNamespace(returncode=0,stdout='nvidia-utils 999.00.00-1\n')
            result=modules.inspect(ROOT,root,'7.3.6-test',query)
            self.assertFalse(result['available'])
            self.assertIn('999.00.00','; '.join(result['issues']))

    def test_missing_exact_headers_is_reported_before_install(self):
        with tempfile.TemporaryDirectory() as tmp:
            query=lambda *a,**kw:SimpleNamespace(returncode=1,stdout='')
            result=modules.inspect(ROOT,Path(tmp),'7.3.6-test',query)
            self.assertIn('Headers matching','; '.join(result['issues']))

    def test_repository_version_parser_handles_epochs(self):
        query=lambda *a,**kw:SimpleNamespace(returncode=0,stdout='Name : nvidia-open-dkms\nVersion : 1:620.85.02-3\n')
        value=modules.package_version('nvidia-open-dkms',True,query)
        self.assertEqual(modules.driver_version(value),'620.85.02')

    def test_unsupported_kernel_is_never_marked_available(self):
        with tempfile.TemporaryDirectory() as tmp:
            query=lambda *a,**kw:SimpleNamespace(returncode=1,stdout='')
            result=modules.inspect(ROOT,Path(tmp),'99.0.0-test',query)
            self.assertIn('No reviewed module recipe','; '.join(result['issues']))


if __name__=='__main__':unittest.main()
