#!/usr/bin/env python3
"""Run actual NVKMS switch function with a faulted RM boundary, never hardware."""
from pathlib import Path
import subprocess
import tempfile
root = Path(__file__).resolve().parents[2]
source = (root/'src/nvidia-modeset/src/nvkms-rm.c').read_text()
start = source.index('struct NvRmMuxSwitchResult nvRmMuxSwitchResult(')
end = source.index('\n/*!', start)
body = source[start:end]
a = source.index('NvMuxState nvRmMuxState(')
b = source.index('void nvRmRegisterBacklight(', a)
body = 'NvMuxState nvRmMuxState(const NVDpyEvoRec *pDpyEvo);\n' + body + source[a:b]
harness = (root/'tests/mux-discovery/switch-failure.c').read_text()
header = (root/'src/nvidia-modeset/include/nvkms-rm.h').read_text()
types = header[header.index('enum NvRmMuxSubmission {'):header.index('struct NvRmMuxSwitchResult nvRmMuxSwitchResult(')]
guard_start = body.index('    if (ret != NVOS_STATUS_SUCCESS)')
guard_end = body.index('\n    /*', guard_start)
unguarded = body[:guard_start] + body[guard_end:]
misclassified = body.replace('.submission = NV_RM_MUX_UNRESOLVED', '.submission = NV_RM_MUX_NOT_SUBMITTED')
assert misclassified != body
no_route_check = body.replace('nvRmMuxState(pDpyEvo) != MUX_STATE_DISCRETE', 'FALSE')
assert no_route_check != body
flags = ['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-O1', '-g',
         '-fno-omit-frame-pointer', '-fsanitize=address,undefined',
         '-fno-sanitize-recover=all', '-I'+str(root/'src/common/sdk/nvidia/inc'),
         '-I'+str(root/'src/nvidia-modeset/include'), '-I'+str(root/'src/common/unix/common/inc')]
with tempfile.TemporaryDirectory(prefix='mux-switch-failure-') as directory:
    directory = Path(directory)
    for name, implementation in [('actual', body), ('unguarded', unguarded),
                                 ('misclassified', misclassified), ('no-route-check', no_route_check)]:
        program, binary = directory/(name+'.c'), directory/name
        program.write_text(harness.replace('/* IMPLEMENTATION */', types + implementation))
        subprocess.run([*flags, str(program), '-o', str(binary)], check=True)
        result = subprocess.run([str(binary)], capture_output=True, text=True)
        if name == 'actual':
            if result.returncode:
                raise RuntimeError(result.stderr)
            print(result.stdout, end='')
        else:
            if result.returncode == 0 or 'line ' not in result.stderr:
                raise RuntimeError('Negative control did not fail at its assertion: '+result.stderr)
            print(f'PASS: negative control detected {name}')
