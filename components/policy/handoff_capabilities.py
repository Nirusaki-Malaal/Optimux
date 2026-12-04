"""Read coordinator ABI features without opening DRM or binding a handoff."""
import fcntl
import os
import struct

CAP_SOFTWARE_ADOPTION=1
CAPABILITIES_IOCTL=0xc0204847


def capabilities():
    payload=bytearray(struct.pack('IIQQQ',1,0,0,0,0))
    try:
        fd=os.open('/dev/dmux-manual',os.O_RDONLY|os.O_CLOEXEC|os.O_NOFOLLOW)
        try:fcntl.ioctl(fd,CAPABILITIES_IOCTL,payload,True)
        finally:os.close(fd)
        abi,reserved,features,pad0,pad1=struct.unpack('IIQQQ',payload)
        if abi!=1 or reserved or pad0 or pad1:raise ValueError('Invalid coordinator capabilities reply')
        if features&CAP_SOFTWARE_ADOPTION:return dict(software_adoption=True,error=None)
        return dict(software_adoption=False,error='Loaded coordinator does not support software adoption; install the updated boot image and reboot.')
    except (OSError,ValueError) as error:
        return dict(software_adoption=False,error=f'Coordinator capability query failed: {error}. Install the updated boot image and reboot.')
