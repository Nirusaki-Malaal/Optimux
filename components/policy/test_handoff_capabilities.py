"""Coordinator reply fixtures, not kernel/hardware validation."""
import errno
import os
import struct
import unittest
from unittest.mock import patch
import handoff_capabilities as module


class CoordinatorCapabilitiesTests(unittest.TestCase):
    def test_query_is_read_only_and_closes_its_fd(self):
        def ioctl(fd,command,payload,mutate):
            self.assertEqual((fd,command,mutate),(42,module.CAPABILITIES_IOCTL,True))
            self.assertEqual(struct.unpack('IIQQQ',payload),(1,0,0,0,0))
            payload[:]=struct.pack('IIQQQ',1,0,1,0,0)
        with patch.object(module.os,'open',return_value=42) as opened,patch.object(module.os,'close') as closed,patch.object(module.fcntl,'ioctl',side_effect=ioctl):
            self.assertTrue(module.capabilities()['software_adoption'])
            opened.assert_called_once_with('/dev/dmux-manual',os.O_RDONLY|os.O_CLOEXEC|os.O_NOFOLLOW)
            closed.assert_called_once_with(42)

    def test_old_module_cannot_advertise_support(self):
        with patch.object(module.os,'open',return_value=42),patch.object(module.os,'close') as closed,patch.object(module.fcntl,'ioctl',side_effect=OSError(errno.ENOTTY,'old ABI')):
            result=module.capabilities()
            self.assertFalse(result['software_adoption'])
            self.assertIn('reboot',result['error'])
            closed.assert_called_once_with(42)

    def test_kwin_readiness_requires_the_actual_loaded_feature(self):
        from adapters import kwin
        import json
        with patch.object(kwin,'bus',return_value=json.dumps(dict(api_version=1,backend='kwin',controller_ready=True))),patch.object(module,'capabilities',return_value=dict(software_adoption=False,error='old module')):
            status=kwin.query()
            self.assertFalse(status['controller_ready'])
            self.assertEqual(status['controller_error'],'old module')


if __name__=='__main__':unittest.main()
