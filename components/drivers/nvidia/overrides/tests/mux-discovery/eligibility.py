#!/usr/bin/env python3
"""Extract the actual eligibility query and fault-test its RM boundary."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
source = (root/'src/nvidia-modeset/src/nvkms-rm.c').read_text()
start = source.index('static NVDpyIdList GetValidMuxDpys(')
end = source.index('\nvoid nvRmMuxInit(', start)
body = source[start:end]
harness = (root/'tests/mux-discovery/eligibility.c').read_text()
flags = ['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-O1', '-g',
         '-fno-omit-frame-pointer', '-fsanitize=address,undefined',
         '-fno-sanitize-recover=all', '-I'+str(root/'src/common/sdk/nvidia/inc'),
         '-I'+str(root/'src/common/unix/common/inc')]
with tempfile.TemporaryDirectory(prefix='mux-eligibility-') as directory:
    directory = Path(directory)
    for name, implementation in [('actual', body), ('accept-error-mask', body.replace(
            'return nvNvU32ToDpyIdList(0);', 'return nvNvU32ToDpyIdList(params.muxDisplayMask);'))]:
        program = directory/(name+'.c')
        binary = directory/name
        program.write_text(harness.replace('/* IMPLEMENTATION */', implementation))
        subprocess.run([*flags, str(program), '-o', str(binary)], check=True)
        result = subprocess.run([str(binary)], capture_output=True, text=True)
        if name == 'actual':
            result.check_returncode()
            print(result.stdout, end='')
        else:
            if result.returncode == 0 or 'line ' not in result.stderr:
                raise RuntimeError('Negative control did not fail at the expected assertion: '+result.stderr)
            print('PASS: negative control detected acceptance of an error reply mask')
