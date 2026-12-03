"""Read-only collection with explicit filesystem and session-bus fixtures."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'components/policy'))
import hardware_check as check


def table(payload):
    data = bytearray(36) + payload
    data[:4] = b'DSDT'
    data[4:8] = len(data).to_bytes(4,'little')
    data[9] = (-sum(data)) % 256
    return bytes(data)


def method(name, code=b'\xa4\x01'):
    body = name.encode() + b'\x01' + code
    length = len(body) + 1
    if length < 64:
        size = bytes([length])
    else:
        length += 1
        size = bytes([0x40 | (length & 15), length >> 4])
    return b'\x14' + size + body


class HardwareCheckTests(unittest.TestCase):
    def fixture(self, root):
        paths = {'sys/class/dmi/id/sys_vendor':'Acer',
                 'sys/class/dmi/id/product_name':'Predator PHN16-71',
                 'sys/class/dmi/id/bios_version':'fixture-bios',
                 'proc/cpuinfo':'model name : Intel Core i7-13700HX',
                 'proc/sys/kernel/osrelease':'fixture-kernel'}
        for pci,vendor in [('0000:00:02.0','0x8086'),('0000:01:00.0','0x10de')]:
            for key,value in [('class','0x030000'),('vendor',vendor),('device','0x0001')]:
                paths['sys/bus/pci/devices/'+pci+'/'+key] = value
        data = table(method('MXDS'))
        for relative,value in paths.items():
            p=root/relative;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(value)
        p=root/'sys/firmware/acpi/tables/DSDT';p.parent.mkdir(parents=True);p.write_bytes(data)
        reference = root/'reference.json'
        reference.write_text(json.dumps(dict(dmi_family=dict(vendor='Acer',product='Predator PHN16-71'),
            method_sha256=dict(MXDS=next(iter(check.method_hashes(data,'MXDS')))))))
        profiles = root/'profiles';profiles.mkdir()
        (profiles/'fixture.json').write_text(json.dumps(dict(id='fixture',dmi=dict(vendor='Acer',product='Predator PHN16-71',bios='fixture-bios'),
            firmware_tables=[dict(signature='DSDT',length=len(data),sha256=hashlib.sha256(data).hexdigest())])))
        return reference,profiles

    def collect(self, root, reference, profiles):
        return check.collect(root,reference,profiles,session_reader=lambda:dict(state='experimental-adapter',native_verified=True))

    def test_matching_fingerprints_never_authorize_switching(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);reference,profiles=self.fixture(root)
            value=self.collect(root,reference,profiles)
            self.assertTrue(value['method_code_matches']['MXDS'])
            self.assertEqual(value['exact_profiles'],['fixture'])
            self.assertEqual(len(value['gpus']),2)
            self.assertFalse(value['ready_for_switching'])
            self.assertFalse(value['firmware_methods_executed'])
            self.assertFalse(value['gpu_devices_opened'])
            self.assertNotIn('serial',json.dumps(value))
            self.assertTrue(value['blockers'])

    def test_bad_checksum_is_not_firmware_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);reference,profiles=self.fixture(root)
            p=root/'sys/firmware/acpi/tables/DSDT';data=bytearray(p.read_bytes());data[-1]^=1;p.write_bytes(data)
            value=self.collect(root,reference,profiles)
            self.assertEqual(value['firmware_tables'],[])
            self.assertFalse(value['method_code_matches']['MXDS'])
            self.assertEqual(value['exact_profiles'],[])
            self.assertTrue(value['firmware_errors'])

    def test_missing_tables_are_unknown_and_no_profile_matches(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);reference,profiles=self.fixture(root)
            (root/'sys/firmware/acpi/tables/DSDT').unlink()
            value=self.collect(root,reference,profiles)
            self.assertFalse(value['ready_for_switching'])
            self.assertFalse(value['method_code_matches']['MXDS'])
            self.assertEqual(value['exact_profiles'],[])

    def test_different_board_is_not_accepted_by_method_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);reference,profiles=self.fixture(root)
            (root/'sys/class/dmi/id/product_name').write_text('Other board')
            value=self.collect(root,reference,profiles)
            self.assertTrue(any('Different DMI' in reason for reason in value['blockers']))

    def test_method_digest_handles_multibyte_lengths_and_ignores_references(self):
        for code in (b'\xa4\x01',b'\xa3'*80):
            value=table(method('MXDS',code))
            self.assertEqual(check.method_hashes(value,'MXDS'),{hashlib.sha256(b'\x01'+code).hexdigest()})
        self.assertEqual(check.method_hashes(table(b'MXDS'+b'\0'*10),'MXDS'),set())
        self.assertEqual(check.method_hashes(table(b'\x14\x3fMXDS\x01'),'MXDS'),set())

    def test_kwin_status_never_activates_an_absent_compositor(self):
        with patch.object(check.shutil,'which',return_value='/fixture/gdbus'),patch.object(check.subprocess,'run',return_value=SimpleNamespace(stdout="(['org.freedesktop.DBus'],)")) as run:
            self.assertEqual(check.kwin_status()['state'],'not-running')
            self.assertEqual(run.call_count,1)
            self.assertIn('org.freedesktop.DBus.ListNames',run.call_args.args[0])

    def test_kwin_probe_calls_status_only(self):
        replies=[SimpleNamespace(stdout="(['org.kde.KWin'],)"),SimpleNamespace(stdout='(\'{"available_targets": []}\',)')]
        with patch.object(check.shutil,'which',return_value='/fixture/gdbus'),patch.object(check.subprocess,'run',side_effect=replies) as run:
            self.assertEqual(check.kwin_status()['state'],'experimental-adapter')
            self.assertEqual(run.call_args.args[0][-1],'org.optimux.Handoff1.status')
            self.assertNotIn('switchGpu',' '.join(run.call_args.args[0]))

    def test_sudo_queries_the_original_desktop_user_bus(self):
        with patch.dict(check.os.environ, SUDO_UID='1234'), patch.object(check.os,'geteuid',return_value=0), patch.object(check.pwd,'getpwuid',return_value=SimpleNamespace(pw_name='fixture')), patch.object(check.Path,'stat',return_value=SimpleNamespace(st_uid=1234)), patch.object(check.shutil,'which',side_effect=lambda name:'/fixture/'+name), patch.object(check.subprocess,'run',return_value=SimpleNamespace(stdout="(['org.freedesktop.DBus'],)")) as run:
            self.assertEqual(check.kwin_status()['state'],'not-running')
            self.assertEqual(run.call_args.args[0][:4],['/fixture/runuser','-u','fixture','--'])
            self.assertEqual(run.call_args.kwargs['env']['DBUS_SESSION_BUS_ADDRESS'],'unix:path=/run/user/1234/bus')


if __name__=='__main__':unittest.main()
