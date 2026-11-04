#!/usr/bin/env python3
"""Compile the actual kernel function body with fault-injected ACPI boundaries."""
from pathlib import Path
import subprocess
import sys
import tempfile
root=Path(__file__).resolve().parents[2]
source=(root/'kernel-open/nvidia/nv-acpi.c').read_text()
start=source.index('NV_STATUS NV_API_CALL nv_acpi_ddc_method(')
brace=source.index('{',start);end=brace+1;depth=1
while depth:
    if source[end]=='{':depth+=1
    elif source[end]=='}':depth-=1
    end+=1
function=source[start:end]
harness=(root/'tests/acpi-ddc/harness.c').read_text()
assert harness.count('/* IMPLEMENTATION */')==1
out=root/'tests/acpi-ddc/build';out.mkdir(exist_ok=True)
program=out/'test.c';program.write_text(harness.replace('/* IMPLEMENTATION */',function))
def build(program,binary):
    subprocess.run(['cc','-I',str(root/'src/common/sdk/nvidia/inc'),'-std=gnu11','-Wall','-Wextra','-Werror','-Wno-missing-field-initializers','-O1','-g','-fno-omit-frame-pointer','-fsanitize=address,undefined','-fno-sanitize-recover=all',str(program),'-o',str(binary)],check=True)
build(program,out/'test')
subprocess.run([str(out/'test')],check=True)
# Exercise the actual OS wrapper too; it previously discarded this identity.
os_source=(root/'src/nvidia/arch/nvalloc/unix/src/os.c').read_text()
bridge_start=os_source.index('NV_STATUS osCallACPI_DDC');bridge_end=os_source.index('}',os_source.index('{',bridge_start))+1
# This wrapper includes an inner if block, so count all braces.
bridge_brace=os_source.index('{',bridge_start);bridge_end=bridge_brace+1;bridge_depth=1
while bridge_depth:
    if os_source[bridge_end]=='{':bridge_depth+=1
    elif os_source[bridge_end]=='}':bridge_depth-=1
    bridge_end+=1
bridge=os_source[bridge_start:bridge_end]
bridge_program=out/'bridge.c'
bridge_program.write_text((root/'tests/acpi-ddc/bridge.c').read_text().replace('/* IMPLEMENTATION */',bridge))
build(bridge_program,out/'bridge');subprocess.run([str(out/'bridge')],check=True)

if '--negative-controls' in sys.argv:
    variants=[
        ('drop-exact-identity',function.replace('if (acpiId != 0)', 'if (0 && acpiId != 0)')),
        ('choose-first-panel',function.replace('lcd_dev_handle = handle;', 'lcd_dev_handle = handle; break;')),
        ('accept-malformed-reply',function.replace('NV_STATUS result = NV_ERR_INVALID_DATA;', 'NV_STATUS result = NV_OK;')),
        ('retain-stale-length',function.replace('*pSize = 0;', '/* no length reset */')),
        ('leak-failed-reply',function.replace('kfree(output.pointer);\n            continue;', '/* leak failed allocation */\n            continue;')),
        ('ignore-caller-capacity',function.replace('if (ddc->buffer.length > capacity)', 'if (0)')),
    ]
    for name,mutated in variants:
        assert mutated!=function,name
        with tempfile.TemporaryDirectory(prefix='ddc-negative-') as tmp:
            tmp=Path(tmp);program=tmp/'test.c';binary=tmp/'test'
            program.write_text(harness.replace('/* IMPLEMENTATION */',mutated))
            build(program,binary)
            result=subprocess.run([str(binary)],capture_output=True,text=True)
            if result.returncode==0 or 'line ' not in result.stderr:
                raise RuntimeError(f'{name}: expected assertion failure, got {result.returncode}: {result.stderr}')
            print(f'PASS: negative control detected {name}',flush=True)
