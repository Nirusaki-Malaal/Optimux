"""Download interruptions exercised with explicit HTTP transport doubles."""
import hashlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.error

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'installer'))
import backend


class DownloadRetryTests(unittest.TestCase):
    def test_transient_network_failure_retries_and_verifies_bytes(self):
        content=b'verified release'
        catalog=dict(tag='test',assets={'test.tar.gz':dict(sha256=hashlib.sha256(content).hexdigest())})
        with tempfile.TemporaryDirectory() as folder,patch.object(backend,'catalog',return_value=catalog),patch.object(backend.shutil,'which',return_value=None),patch.object(backend.urllib.request,'urlopen',side_effect=[urllib.error.URLError('connection reset'),io.BytesIO(content)]) as request,patch.object(backend.time,'sleep'):
            target=backend.fetch('test.tar.gz',Path(folder),lambda *_:None)
            self.assertEqual(target.read_bytes(),content)
            self.assertEqual(request.call_count,2)
    def test_missing_asset_is_not_retried_or_cached(self):
        catalog=dict(tag='test',assets={'test.tar.gz':dict(sha256='0'*64)})
        error=urllib.error.HTTPError('https://example.invalid/release',404,'not found',{},None)
        with tempfile.TemporaryDirectory() as folder,patch.object(backend,'catalog',return_value=catalog),patch.object(backend.shutil,'which',return_value=None),patch.object(backend.urllib.request,'urlopen',side_effect=error) as request:
            with self.assertRaisesRegex(RuntimeError,'Download failed'):backend.fetch('test.tar.gz',Path(folder),lambda *_:None)
            self.assertEqual(request.call_count,1)
            self.assertFalse((Path(folder)/'test.tar.gz').exists())


if __name__=='__main__':unittest.main()
