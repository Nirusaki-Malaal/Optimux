"""DKMS integration failure paths; process doubles do not validate GPU hardware."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import stat
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[2] / 'components/packaging/dkms'


def module(name):
    spec = importlib.util.spec_from_file_location('optimux_dkms_' + name, BASE / (name + '.py'))
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


class NvidiaTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.driver = module('nvidia')

    def tree(self, name, contents):
        root = self.root / name
        root.mkdir()
        for directory in ('kernel-open', 'src'):
            (root / directory).mkdir()
            (root / directory / 'source.c').write_text(contents)
        return root

    def test_completed_candidate_publishes_together(self):
        target = self.tree('build', 'stock')
        candidate = self.tree('candidate', 'patched')
        (candidate / 'optimux-stock-port.json').write_text('{}')
        self.driver.publish(candidate, target)
        self.assertTrue((target / 'optimux-stock-port.json').is_file())
        for directory in ('kernel-open', 'src'):
            self.assertEqual((target / directory / 'source.c').read_text(), 'patched')

    def test_publish_error_restores_stock_tree(self):
        target = self.tree('build', 'stock')
        candidate = self.tree('candidate', 'patched')
        (candidate / 'optimux-stock-port.json').write_text('{}')
        rename = Path.rename
        def fail(source, destination):
            if source == candidate / 'src':
                raise OSError('filesystem failure')
            return rename(source, destination)
        with patch.object(Path, 'rename', fail):
            with self.assertRaises(OSError):
                self.driver.publish(candidate, target)
        for directory in ('kernel-open', 'src'):
            self.assertEqual((target / directory / 'source.c').read_text(), 'stock')
        self.assertFalse((target / 'optimux-stock-port.json').exists())

    def test_unreviewed_version_keeps_stock_without_nested_build(self):
        source = self.root / 'package'
        source.mkdir()
        (source / 'recipe.json').write_text(json.dumps({'kernel': '7.3.6', 'nvidia': ['620.85.02']}))
        target = self.tree('build', 'stock')
        (target / 'version.mk').write_text('NVIDIA_VERSION = 999.00.00\n')
        with patch.object(self.driver, 'SOURCE', source), patch.object(self.driver, 'STATE', self.root / 'state'), \
                patch.object(self.driver.Path, 'cwd', return_value=target), patch.object(self.driver.subprocess, 'run') as run:
            self.driver.prepare('7.3.6-arch1-2')
        run.assert_not_called()
        self.assertEqual((target / 'kernel-open/source.c').read_text(), 'stock')
        self.assertEqual(json.loads((self.root / 'state/7.3.6-arch1-2.json').read_text())['state'], 'stock')

    def test_stock_build_does_not_require_registry_symbols(self):
        with patch.object(self.driver.Path, 'cwd', return_value=self.root), \
                patch.object(Path, 'is_file', return_value=False), patch.object(self.driver.subprocess, 'run') as run:
            self.driver.build('6.18.66-1-lts')
        command = run.call_args.args[0]
        self.assertFalse(any(value.startswith('KBUILD_EXTRA_SYMBOLS=') for value in command))

    def test_patched_build_uses_matching_kernel_symbols(self):
        with patch.object(Path, 'is_file', return_value=True), patch.object(self.driver.subprocess, 'run') as run:
            self.driver.build('7.3.6-arch1-2')
        self.assertIn('KBUILD_EXTRA_SYMBOLS=/var/lib/optimux/dkms/sdk/7.3.6-arch1-2/Module.symvers', run.call_args.args[0])


class RuntimeTests(unittest.TestCase):
    def test_published_runtime_is_traversable_by_desktop_users(self):
        runtime = module('runtime')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            binary = root / 'niri'
            binary.write_bytes(b'fixture binary; not executed')
            profile = root / 'profile.json'
            profile.write_text('{}')
            settings = root / 'system.json'
            settings.write_text(json.dumps({'profile': str(profile)}))
            record = dict(path=str(binary), sha256=hashlib.sha256(binary.read_bytes()).hexdigest(), elf_build_id='fixture')
            with patch.object(runtime, 'ROOT', root / 'runtimes'), patch.object(runtime, 'STATE', root / 'state'), \
                    patch.object(runtime, 'BINARY', binary), patch.object(runtime, 'SETTINGS', settings), \
                    patch.object(runtime, 'info', side_effect=lambda k, n, f: 'optimus_registry' if f == 'depends' else '620.85.02'), \
                    patch.object(runtime, 'module_record', return_value=record), \
                    patch.object(runtime.subprocess, 'run'), patch.object(runtime, 'select'):
                destination = runtime.activate('7.3.6-arch1-2')
                self.assertEqual(stat.S_IMODE(destination.stat().st_mode), 0o755)
                destination.chmod(0o700)
                self.assertEqual(runtime.activate('7.3.6-arch1-2'), destination)
                self.assertEqual(stat.S_IMODE(destination.stat().st_mode), 0o755)

    def test_driver_fallback_replaces_previously_packed_modules(self):
        runtime = module('runtime')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            kernel = root / '7.3.6-arch1-2'
            (kernel / 'build').mkdir(parents=True)
            state = root / 'state'
            state.mkdir()
            (state / 'runtime-7.3.6-arch1-2.json').write_text('{}')
            with patch.object(runtime, 'STATE', state), patch.object(Path, 'iterdir', return_value=iter([kernel])), \
                    patch.object(runtime, 'activate', return_value=None), patch.object(runtime.subprocess, 'run') as run:
                runtime.synchronize(tool='mkinitcpio')
            run.assert_called_once_with(['mkinitcpio', '-P'], check=True)

    def test_unsupported_kernel_keeps_selector(self):
        runtime = module('runtime')
        with patch.object(runtime, 'info') as info:
            self.assertIsNone(runtime.activate('6.18.66-1-lts'))
        info.assert_not_called()

    def test_stock_driver_never_becomes_a_switching_runtime(self):
        runtime = module('runtime')
        with patch.object(runtime, 'info', return_value='drm,drm_kms_helper'), \
                patch.object(runtime.subprocess, 'run'), patch.object(runtime, 'module_record') as record:
            self.assertIsNone(runtime.activate('7.3.6-arch1-2'))
        record.assert_not_called()

    def test_ready_without_current_kernel_record_is_false(self):
        runtime = module('runtime')
        with tempfile.TemporaryDirectory() as directory, patch.object(runtime, 'STATE', Path(directory)):
            self.assertEqual(runtime.ready(), 1)

    def test_bad_archive_is_rejected_before_source_staging(self):
        installer = module('install')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / 'source.tar.xz'
            archive.write_bytes(b'corrupted download')
            target = root / 'package'
            with self.assertRaisesRegex(ValueError, 'checksum'):
                installer.package(archive, target)
            self.assertFalse(target.exists())


if __name__ == '__main__':
    unittest.main()
