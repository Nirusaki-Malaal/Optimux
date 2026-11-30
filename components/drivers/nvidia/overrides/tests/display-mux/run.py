#!/usr/bin/env python3
"""Build actual MUX query with upstream headers and a read-only ioctl fault double."""
from pathlib import Path
import shlex
import tempfile
import sys
import subprocess

root=Path(__file__).resolve().parents[2]
work=root/'src/nvidia-modeset'
command=subprocess.check_output(['make','--dry-run','-B','NV_VERBOSE=1','_out/Linux_x86_64/nvkms-kapi-mux.o'],cwd=work,text=True)
line=next(line for line in command.splitlines() if ' -c kapi/src/nvkms-kapi-mux.c ' in line)
tokens=shlex.split(line)
flags=[]
i=1
while i<len(tokens):
    token=tokens[i]
    if token in ['-I','-include']:
        flags.extend(tokens[i:i+2]);i+=2;continue
    if token.startswith(('-I','-D')):
        flags.append(token)
    i+=1
out=root/'tests/display-mux/build'
out.mkdir(exist_ok=True)
base_args=['cc',*flags,'-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-Wno-missing-field-initializers','-O1','-g','-fno-omit-frame-pointer','-fsanitize=address,undefined','-fno-sanitize-recover=all',str(root/'tests/display-mux/query.c'),'kapi/src/nvkms-kapi-mux.c','kapi/src/nvkms-kapi-version.c','-o',str(out/'query')]
subprocess.run(base_args,cwd=work,check=True)
subprocess.run([str(out/'query')],check=True)

if '--negative-controls' in sys.argv:
    source=(work/'kapi/src/nvkms-kapi-mux.c').read_text()
    header=(root/'src/common/unix/common/inc/nv_dpy_id.h').read_text()
    version=(work/'kapi/src/nvkms-kapi-version.c').read_text()
    variants=[
        ('accept-uninitialized',source.replace('if ((nvDpyIdListToNvU32(discovery.reply.muxDpys) & display) == 0)', 'if (0)'),None,'line ',None),
        ('accept-multi-display',source.replace('display == 0 || (display & (display - 1)) != 0', 'display == 0'),None,'line ',None),
        ('invent-route',source.replace('/* Never interpret UNKNOWN, GET or a future enum as a real route. */', 'info->state = NVKMS_KAPI_DISPLAY_MUX_STATE_DISCRETE;'),None,'line ',None),
        ('signed-display-shift',source,header.replace('1U << (nv_ffs(val)-1)','1 << (nv_ffs(val)-1)'),'runtime error: left shift',None),
    ]
    rejected='funcsTable->versionString == NULL ||\n        nvkms_strcmp(funcsTable->versionString, version) != 0'
    assert rejected in version
    variants.append(('accept-stock-abi',source,None,'line ',version.replace(rejected,'0')))
    for name,mutated,mutated_header,expected,mutated_version in variants:
        assert mutated != source or (mutated_header is not None and mutated_header != header) or (mutated_version is not None and mutated_version != version), name
        with tempfile.TemporaryDirectory(prefix='mux-negative-') as tmp:
            tmp=Path(tmp)
            module=tmp/'nvkms-kapi-mux.c';module.write_text(mutated)
            if mutated_header is not None:
                (tmp/'nv_dpy_id.h').write_text(mutated_header)
            args=base_args.copy()
            args[1:1]=['-I',str(tmp)]
            args[args.index('kapi/src/nvkms-kapi-mux.c')]=str(module)
            if mutated_version is not None:
                version_file=tmp/'nvkms-kapi-version.c';version_file.write_text(mutated_version)
                args[args.index('kapi/src/nvkms-kapi-version.c')]=str(version_file)
            args[-1]=str(tmp/'query')
            subprocess.run(args,cwd=work,check=True)
            result=subprocess.run([args[-1]],capture_output=True,text=True)
            if result.returncode == 0 or expected not in result.stderr:
                raise RuntimeError(f'{name}: expected regression diagnostic; got {result.returncode}: {result.stderr}')
            print(f'PASS: negative control detected {name}',flush=True)
