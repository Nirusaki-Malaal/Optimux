"""Portable host paths with filesystem fixtures and process doubles."""
from pathlib import Path
import json
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'installer'))
import backend,compositors,dependencies,host,modules


class HostCapabilitiesTests(unittest.TestCase):
    def test_rpm_nvidia_library_detected_without_opening_gpu(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);lib=root/'usr/lib64';lib.mkdir(parents=True)
            (lib/'libnvidia-ml.so.620.85.02').write_bytes(b'not opened as a library')
            (lib/'libnvidia-ml.so.1').symlink_to('libnvidia-ml.so.620.85.02')
            self.assertEqual(host.nvidia_version(root),'620.85.02')

    def test_nobara_is_not_rejected_by_distro_name(self):
        with patch.object(backend.platform,'freedesktop_os_release',return_value={'ID':'nobara'}), \
             patch.object(backend.platform,'machine',return_value='x86_64'):
            self.assertTrue(backend.inspect()['supported'])

    def test_kwin_version_falls_back_to_binary_on_rpm_host(self):
        def query(cmd,**kw):
            if cmd[0]=='pacman':raise FileNotFoundError('pacman')
            return SimpleNamespace(returncode=0,stdout='kwin 6.8.4\n')
        info=compositors.detect({'XDG_CURRENT_DESKTOP':'KDE','XDG_SESSION_TYPE':'wayland'},query)
        self.assertEqual(info['version'],'6.8.4')

    def test_dependency_mapping_uses_tools_not_distro_names(self):
        with patch.object(host,'manager',return_value='dnf'):
            needed=dependencies.packages('control',query=lambda *a,**kw:SimpleNamespace(returncode=1),which=lambda _:None)
            self.assertIn('libX11-devel',needed);self.assertIn('gcc',needed)
            self.assertNotIn('base-devel',needed)

    def test_package_commands_share_one_installer(self):
        for manager,expected in [('pacman','pacman'),('dnf','dnf'),('apt-get','apt-get')]:
            self.assertEqual(host.install_command(['dkms'],manager)[0],expected)
        with self.assertRaises(ValueError):host.install_command(['--disableplugin=all'],'dnf')

    def test_read_only_check_reports_missing_firmware_without_selection(self):
        with patch.object(modules,'inspect',return_value={'available':False,'issues':['Firmware requires validation'],'packages':[]}):
            result=backend.plan(source=True,system={'supported':True,'runtime':None,'compositor':{'id':'niri'}})
        self.assertIn('Firmware requires validation',result['blockers'])

    def test_kwin_build_dependencies_use_native_source_metadata(self):
        self.assertEqual(host.build_dependency_command('kwin','dnf'),['dnf','builddep','-y','kwin'])
        self.assertEqual(host.build_dependency_command('kwin','apt-get'),['apt-get','build-dep','-y','kwin'])

    def test_dracut_rebuild_is_pinned_to_target_kernel(self):
        calls=[];kernel='7.3.6-200.nobara.fc44.x86_64'
        host.api['rebuild'](kernel,run=lambda cmd,**kw:calls.append(cmd),tool='dracut')
        self.assertIn(kernel,calls[0]);self.assertIn('--add-drivers',calls[0])
        self.assertEqual(calls[0][-1],'/boot/initramfs-'+kernel+'.img')

    def test_dracut_image_path_does_not_require_arch_pkgbase(self):
        kernel='7.3.6-200.nobara.fc44.x86_64'
        self.assertEqual(host.api['image_path'](kernel,tool='dracut'),Path('/boot/initramfs-'+kernel+'.img'))

    def test_locally_built_bundle_records_actual_distribution(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);bundle=root/'bundle';bundle.mkdir()
            (bundle/'manifest.json').write_text(json.dumps({'version':'test','components':{}}))
            with patch.object(backend.platform,'freedesktop_os_release',return_value={'ID':'nobara'}):
                result=backend.configured_bundle(bundle,root/'configured','kwin','/runtime','none')
            self.assertEqual(json.loads((result/'manifest.json').read_text())['distributions'],['nobara'])
