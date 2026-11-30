import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


def module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT/'tools/system'/(name+'.py'))
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


class TrackerTests(unittest.TestCase):
    def test_current_timing_logs_publish_completed_route(self):
        tracker = module('route_tracker')
        lines = ['dmux-phn16 tx=3 op=26 stage=7 target=2 result=0 route=2 aux_held=1 uncertain=0 elapsed_us=42077',
                 'dmux-phn16 tx=3 op=27 stage=8 target=2 result=0 route=0 aux_held=1 uncertain=0 elapsed_us=52185']
        values = []
        tracker.record(lines, values.append)
        self.assertEqual(values[-1], 'nvidia')

    def test_uncertain_or_unpaired_present_never_confirms(self):
        tracker = module('route_tracker')
        for lines in [
            ['dmux-phn16 tx=3 op=27 stage=8 target=2 result=0 route=0 aux_held=1 uncertain=0'],
            ['dmux-phn16 tx=3 op=26 stage=7 target=2 result=0 route=2 aux_held=1 uncertain=1',
             'dmux-phn16 tx=3 op=27 stage=8 target=2 result=0 route=0 aux_held=1 uncertain=0']]:
            values = []
            tracker.record(lines, values.append)
            self.assertNotIn('nvidia', values)


class GreeterTests(unittest.TestCase):
    def test_profile_selects_card_without_fixed_pci_or_card_number(self):
        greeter = module('greeter')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            profile = {'dmi': {'vendor': 'Fixture', 'product': 'Laptop', 'bios': '1'},
                       'endpoints': {'discrete': {'pci_driver': 'nvidia', 'acpi_gpu': '\\_SB.GPU'}}}
            path = root/'profile.json'
            path.write_text(json.dumps(profile))
            dmi = root/'sys/class/dmi/id'
            dmi.mkdir(parents=True)
            for name, value in [('sys_vendor','Fixture'),('product_name','Laptop'),('bios_version','1')]:
                (dmi/name).write_text(value)
            card = root/'sys/class/drm/card7/device'
            (card/'firmware_node').mkdir(parents=True)
            (card/'driver').symlink_to('/sys/bus/pci/drivers/nvidia')
            (card/'firmware_node/path').write_text('\\_SB.GPU')
            route = root/'run/optimus-greeter-route'
            route.mkdir(parents=True)
            (route/'route').write_text('nvidia')
            result = greeter.command({'profile': str(path)}, root)
            self.assertIn('--drm-device=card7', result)
            (dmi/'bios_version').write_text('unsupported')
            self.assertEqual(greeter.command({'profile': str(path)}, root), ['/usr/bin/weston','--shell=kiosk'])


if __name__ == '__main__':
    unittest.main()
