import hashlib
import io
import sys
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'installer'))
import backend
import cli


class InstallerTests(unittest.TestCase):
    def test_unsupported_host_is_rejected_before_download(self):
        with patch.object(backend,'inspect',return_value={'supported':False}),patch.object(backend,'fetch') as fetch:
            with self.assertRaisesRegex(RuntimeError,'Arch Linux'):
                backend.install(['niri'],Path('/unused'),lambda *_:None)
            fetch.assert_not_called()

    def test_control_requires_runtime(self):
        with patch.object(backend,'inspect',return_value={'supported':True,'runtime':None}),patch.object(backend,'fetch') as fetch:
            with self.assertRaisesRegex(RuntimeError,'compatible Optimux runtime'):
                backend.install(['control'],Path('/unused'),lambda *_:None)
            fetch.assert_not_called()

    def test_corrupt_download_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(backend,'catalog',return_value={'assets':{'test.tar.gz':{'sha256':'0'*64}},'tag':'test'}),patch.object(backend.shutil,'which',return_value=None),patch.object(backend.urllib.request,'urlopen',return_value=io.BytesIO(b'corrupt')):
                with self.assertRaisesRegex(ValueError,'Checksum mismatch'):
                    backend.fetch('test.tar.gz',Path(directory),lambda *_:None)

    def test_verified_cache_needs_no_network(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'test.tar.gz';path.write_bytes(b'verified')
            data={'assets':{path.name:{'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}}}
            with patch.object(backend,'catalog',return_value=data),patch.object(backend.subprocess,'run') as run:
                self.assertEqual(backend.fetch(path.name,Path(directory),lambda *_:None),path)
                run.assert_not_called()

    def test_archive_links_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            archive=Path(directory)/'bad.tar.gz'
            with tarfile.open(archive,'w:gz') as tar:
                item=tarfile.TarInfo('bundle/link');item.type=tarfile.SYMTYPE;item.linkname='/etc/passwd';tar.addfile(item)
            with self.assertRaisesRegex(ValueError,'Unsafe'):
                backend.extract_bundle(archive,Path(directory)/'output')

    def test_failed_extraction_leaves_no_cached_bundle(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / 'bad.tar.gz'
            with tarfile.open(archive, 'w:gz') as tar:
                item = tarfile.TarInfo('../outside')
                item.size = 1
                tar.addfile(item, io.BytesIO(b'x'))
            destination = Path(directory) / 'bundle'
            with self.assertRaisesRegex(ValueError, 'Unsafe'):
                backend.extract_bundle(archive, destination)
            self.assertFalse(destination.exists())
            self.assertFalse((Path(directory).parent / 'outside').exists())

    def test_missing_manifest_leaves_no_cached_bundle(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / 'empty.tar.gz'
            with tarfile.open(archive, 'w:gz'):
                pass
            destination = Path(directory) / 'bundle'
            with self.assertRaisesRegex(ValueError, 'Missing control bundle'):
                backend.extract_bundle(archive, destination)
            self.assertFalse(destination.exists())

    def test_layout_stays_inside_terminal(self):
        system={'supported':True,'distribution':'arch','architecture':'x86_64','kernel':'7.3.6-arch1-1','runtime':'/runtime'}
        for width,height in [(80,24),(100,28),(120,36)]:
            for y,x,text,_ in cli.frame(width,height,system,{'control'},0,'Ready'):
                self.assertLess(y,height);self.assertLess(x+len(text),width)


if __name__=='__main__':unittest.main()
