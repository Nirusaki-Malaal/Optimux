#!/usr/bin/env python3
"""Compile the actual kernel function body with fault-injected ACPI boundaries."""
from pathlib import Path
import subprocess
import sys
import tempfile
root=Path(__file__).resolve().parents[2]
source=(root/'kernel-open/nvidia/nv-acpi.c').read_text()
start=source.index('NV_STATUS NV_API_CALL nv_acpi_dod_method(')
brace=source.index('{',start);end=brace+1;depth=1
while depth:
    if source[end]=='{':depth+=1
    elif source[end]=='}':depth-=1
    end+=1
function=source[start:end]
harness=(root/'tests/acpi-dod/harness.c').read_text()
assert harness.count('/* IMPLEMENTATION */')==1
out=root/'tests/acpi-dod/build';out.mkdir(exist_ok=True)
program=out/'test.c';program.write_text(harness.replace('/* IMPLEMENTATION */',function))
def build(program,binary):
    subprocess.run(['cc','-I',str(root/'src/common/sdk/nvidia/inc'),'-std=gnu11','-Wall','-Wextra','-Werror','-Wno-missing-field-initializers','-O1','-g','-fno-omit-frame-pointer','-fsanitize=address,undefined','-fno-sanitize-recover=all',str(program),'-o',str(binary)],check=True)
build(program,out/'test')
subprocess.run([str(out/'test')],check=True)
