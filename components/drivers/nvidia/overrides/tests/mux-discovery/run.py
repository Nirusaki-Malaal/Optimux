#!/usr/bin/env python3
from pathlib import Path
import subprocess
import sys
import tempfile
root=Path(__file__).resolve().parents[2]
work=root/'src/nvidia-modeset'
out=root/'tests/mux-discovery/build';out.mkdir(exist_ok=True)
args=['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-missing-field-initializers','-I',str(root/'src/common/sdk/nvidia/inc'),'-I',str(work/'include'),'-O1','-g','-fno-omit-frame-pointer','-fsanitize=address,undefined','-fno-sanitize-recover=all']
impl=work/'src/nvkms-mux-discovery.c'
subprocess.run([*args,str(root/'tests/mux-discovery/mapping.c'),str(impl),'-o',str(out/'mapping')],check=True)
subprocess.run([str(out/'mapping')],check=True)
source=(work/'src/nvkms-rm.c').read_text();start=source.index('static NvU32 InitMuxAcpiMapping(');brace=source.index('{',start);end=brace+1;depth=1
while depth:
    if source[end]=='{':depth+=1
    elif source[end]=='}':depth-=1
    end+=1
program=out/'transport.c';program.write_text((root/'tests/mux-discovery/transport.c').read_text().replace('/* IMPLEMENTATION */',source[start:end]))
subprocess.run([*args,str(program),str(impl),'-o',str(out/'transport')],check=True)
subprocess.run([str(out/'transport')],check=True)

if '--negative-controls' in sys.argv:
    # The real RM handler leaves the caller's outStatus unchanged on success.
    # A nonzero sentinel must therefore reproduce the v2 boot regression.
    with tempfile.TemporaryDirectory(prefix='dod-status-negative-') as tmp:
        tmp=Path(tmp);program=tmp/'transport.c';binary=tmp/'test'
        actual=source[start:end]
        mutated=actual.replace('method.outStatus = NV_OK;', 'method.outStatus = NV_ERR_GENERIC;')
        assert mutated!=actual
        program.write_text((root/'tests/mux-discovery/transport.c').read_text().replace('/* IMPLEMENTATION */',mutated))
        subprocess.run([*args,str(program),str(impl),'-o',str(binary)],check=True)
        result=subprocess.run([str(binary)],capture_output=True,text=True)
        if result.returncode==0 or 'line ' not in result.stderr:
            raise RuntimeError('DOD stale-status negative control did not fail at an assertion')
        print('PASS: negative control detected stale error sentinel on successful DOD query',flush=True)
    body=impl.read_text()
    variants=[
        ('missing-target',body.replace('if (!found)\n        return NV_FALSE;', 'if (!found)\n        return NV_TRUE;')),
        ('guessed-index',body.replace('candidate.mapTable[count].dodIndex = dodIndex;','candidate.mapTable[count].dodIndex = 0;')),
        ('duplicate-dod',body.replace('if (dod[i] == dod[j])','if (0)')),
        ('wrong-subdevice',body.replace('nativeMap->subDeviceInstance != 0 ||','')),
        ('partial-failed-map',body.replace('if (!found)\n        return NV_FALSE;','if (!found) { *mapping = candidate; return NV_FALSE; }')),
    ]
    for name,mutated in variants:
        assert mutated!=body,name
        with tempfile.TemporaryDirectory(prefix='mapping-negative-') as tmp:
            tmp=Path(tmp);module=tmp/'discovery.c';binary=tmp/'test';module.write_text(mutated)
            subprocess.run([*args,str(root/'tests/mux-discovery/mapping.c'),str(module),'-o',str(binary)],check=True)
            result=subprocess.run([str(binary)],capture_output=True,text=True)
            if result.returncode==0 or 'line ' not in result.stderr:
                raise RuntimeError(f'{name}: expected assertion failure, got {result.returncode}: {result.stderr}')
            print(f'PASS: negative control detected {name}',flush=True)
