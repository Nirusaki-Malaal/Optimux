#!/usr/bin/env python3
"""Exercise surgical entry removal and safe repeated installation."""
from pathlib import Path
import importlib.util
import subprocess
import tempfile

root = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('installer', root/'diagnostic-v3/add-grub-entry.py')
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)
normal = """set default=0
menuentry 'Arch Linux' --class arch {
    search --fs-uuid --set=root abc
    linux /boot/vmlinuz-linux root=UUID=abc rw quiet
    initrd /boot/intel-ucode.img /boot/initramfs-linux.img
}
"""
unrelated = """menuentry 'Other OS' {
    echo keep me
}
"""
v3 = installer.make_entry(normal)
v2 = v3.replace('diagnostic-v3', 'diagnostic-v2').replace('diagnostic v3', 'diagnostic v2')
v1 = v3.replace('optimus-discovery-diagnostic-v3', 'optimus-discovery-test').replace('diagnostic v3', 'discovery test')
# Each removed block contributes no changes to surrounding normal/unrelated text.
original = normal + v1 + unrelated + v2 + v3
clean = installer.remove_test_entries(original)
assert clean == normal + unrelated
new = clean + v3
assert installer.remove_test_entries(new) + v3 == new
assert new.startswith(normal)
assert new.count('--id optimus-discovery-diagnostic-v3') == 1
assert '--id optimus-discovery-diagnostic-v2' not in new
assert '--id optimus-discovery-test' not in new
for invalid in [v2.replace('Arch Linux - Optimus ', 'Unrelated '),
                v2.replace('vmlinuz-optimus-discovery-', 'vmlinuz-unrelated-')]:
    try:
        installer.remove_test_entries(normal + invalid)
    except RuntimeError:
        pass
    else:
        raise AssertionError('Unrecognized entry with a reserved ID was removed')
assert installer.remove_test_entries(unrelated) == unrelated
with tempfile.NamedTemporaryFile(mode='w') as stream:
    stream.write(new)
    stream.flush()
    subprocess.run(['grub-script-check', stream.name], check=True)
print('PASS: old entries removed, normal/unrelated text unchanged, reruns keep one v3, unrecognized entries rejected, GRUB syntax valid')
