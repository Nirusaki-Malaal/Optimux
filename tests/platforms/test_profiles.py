import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import runpy
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'components/policy'))
from platform_profiles import load_profile, matches_dmi, firmware_matches, select_profile
spec = importlib.util.spec_from_file_location('generate_kernel', ROOT / 'components/platforms/generate_kernel.py')
generator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(generator)
PROFILE = ROOT / 'components/platforms/profiles/acer-phn16-71-v120.json'


class ProfileTests(unittest.TestCase):
    def fixture(self, root, profile):
        dmi = root / 'sys/class/dmi/id'
        dmi.mkdir(parents=True)
        for key, filename in [('vendor', 'sys_vendor'), ('product', 'product_name'), ('bios', 'bios_version')]:
            (dmi / filename).write_text(profile['dmi'][key])

    def test_existing_profile_preserves_firmware_identity(self):
        p = load_profile(PROFILE)
        self.assertEqual(p['panel_adr'], 0x8000a450)
        self.assertEqual([t['length'] for t in p['firmware_tables']], [240831, 13190, 28470])
        self.assertEqual(p['firmware_tables'][0]['sha256'], '3ec07f538641f60442cd10915d729c16c9de23cdf2b4ad3c136ce3f97bed0791')

    def test_unknown_machine_and_changed_bios_are_rejected(self):
        p = load_profile(PROFILE)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.fixture(root, p)
            self.assertTrue(matches_dmi(p, root))
            (root / 'sys/class/dmi/id/bios_version').write_text('different')
            self.assertFalse(matches_dmi(p, root))
            self.assertIsNone(select_profile(PROFILE.parent, root))

    def test_firmware_check_requires_exact_payload(self):
        p = copy.deepcopy(load_profile(PROFILE))
        data = b'fixture firmware payload' * 3
        p['firmware_tables'] = [{'signature': 'DSDT', 'length': len(data), 'sha256': hashlib.sha256(data).hexdigest()}]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tables = root / 'sys/firmware/acpi/tables'
            tables.mkdir(parents=True)
            (tables / 'DSDT').write_bytes(data)
            self.assertTrue(firmware_matches(p, root))
            (tables / 'DSDT').write_bytes(data[:-1] + b'!')
            self.assertFalse(firmware_matches(p, root))

    def test_another_model_is_profile_data_not_a_code_edit(self):
        p = load_profile(PROFILE)
        p['id'] = 'fixture-other-laptop'
        p['dmi'] = {'vendor': 'Test vendor', 'product': 'Different laptop', 'bios': '2.0'}
        p['endpoints']['discrete']['acpi_gpu'] = '\\_SB_.PCI0.PEG0.GPU0'
        p['output_aliases'] = ['eDP-3', 'eDP-4']
        p['route_readback'] = None
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            catalog = root / 'profiles'
            catalog.mkdir()
            path = catalog / 'fixture.json'
            path.write_text(json.dumps(p))
            self.fixture(root, p)
            self.assertEqual(select_profile(catalog, root), path)
            header = generator.generate(catalog)
            self.assertIn('Different laptop', header)
            self.assertIn('.mxds_zero_readback = false', header)
            self.assertNotIn('Predator', header)

    def test_ambiguous_profiles_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            p = load_profile(PROFILE)
            self.fixture(root, p)
            catalog = root / 'profiles'
            catalog.mkdir()
            for name in ('first', 'second'):
                p['id'] = name
                (catalog / (name + '.json')).write_text(json.dumps(p))
            with self.assertRaisesRegex(ValueError, 'Ambiguous'):
                select_profile(catalog, root)
            with self.assertRaisesRegex(ValueError, 'Ambiguous'):
                generator.generate(catalog)

    def test_unknown_hardware_operations_are_rejected(self):
        for key, value in [('backend', 'unimplemented-amd'), ('route_readback', 'arbitrary-acpi-write')]:
            with self.subTest(key=key), tempfile.TemporaryDirectory() as directory:
                p = load_profile(PROFILE)
                p[key] = value
                path = Path(directory) / 'profile.json'
                path.write_text(json.dumps(p))
                with self.assertRaises(ValueError):
                    load_profile(path)

    def test_fingerprints_cannot_be_omitted(self):
        p = load_profile(PROFILE)
        p['firmware_tables'] = []
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'profile.json'
            path.write_text(json.dumps(p))
            with self.assertRaisesRegex(ValueError, 'fingerprints'):
                load_profile(path)

    def test_generated_kernel_catalog_is_current(self):
        self.assertEqual(generator.generate(PROFILE.parent),
                         (ROOT / 'components/kernel/handoff/core/dmux_platform_profiles.h').read_text())

    def test_boot_preparation_uses_installed_profile_and_rejects_changed_firmware(self):
        sys.path.insert(0, str(ROOT / 'components/packaging'))
        import installer
        import platform_boot
        import test_release
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundle = root / 'bundle'
            prefix = root / 'install'
            test_release.bundle(bundle)
            installer.install(bundle, prefix, ['core'], '/runtime', 'none', check_host=False)
            release = (prefix / 'current').resolve()
            receipt = json.loads((release / 'receipt.json').read_text())
            receipt['components'].append('platform-fixture')
            hardware = load_profile(PROFILE)
            hardware['id'] = 'fixture'
            payload = b'firmware boundary fixture' * 3
            hardware['firmware_tables'] = [{'signature': 'DSDT', 'length': len(payload),
                                           'sha256': hashlib.sha256(payload).hexdigest()}]
            settings = json.loads((release / 'installation.json').read_text())
            settings['platform_profile'] = 'fixture'
            additions = {
                'kernel/vmlinuz': b'kernel boundary fixture',
                'kernel/initramfs.img': b'initramfs boundary fixture',
                'manifests/profiles/fixture.json': json.dumps(dict(id='fixture', kernel='fixture-kernel',
                    product=hardware['dmi']['product'], bios=hardware['dmi']['bios'])).encode(),
                'share/platforms/fixture.json': json.dumps(hardware).encode(),
                'installation.json': json.dumps(settings).encode(),
            }
            for name, data in additions.items():
                path = release / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
                path.chmod(0o644)
                receipt['files'][name] = dict(sha256=installer.sha(path), size=len(data), mode=0o644)
            (release / 'receipt.json').write_text(json.dumps(receipt))
            sysroot = root / 'system'
            self.fixture(sysroot, hardware)
            tables = sysroot / 'sys/firmware/acpi/tables'
            tables.mkdir(parents=True)
            (tables / 'DSDT').write_bytes(payload)
            mount = dict(target='/', fsroot='/', uuid='fixture')
            plan = platform_boot.prepare(prefix, sysroot, mount=mount, cmdline='root=UUID=fixture')
            self.assertFalse(plan['applied'])
            (tables / 'DSDT').write_bytes(payload[:-1] + b'!')
            with self.assertRaisesRegex(ValueError, 'Hardware/firmware'):
                platform_boot.prepare(prefix, sysroot, mount=mount, cmdline='root=UUID=fixture')

    def test_shell_aliases_do_not_assume_edp_one_and_two(self):
        remap = runpy.run_path(str(ROOT / 'components/shells/noctalia/launch.py'))['remap']
        text = '[desktop_widgets.widget.panel]\noutput = "eDP-3"\n[desktop_widgets.widget.external]\noutput = "DP-1"\n'
        result, changed = remap(text, 'eDP-4', ['eDP-3', 'eDP-4'])
        self.assertEqual(changed, ['panel'])
        self.assertIn('output = "eDP-4"', result)
        self.assertIn('output = "DP-1"', result)


if __name__ == '__main__':
    unittest.main()
