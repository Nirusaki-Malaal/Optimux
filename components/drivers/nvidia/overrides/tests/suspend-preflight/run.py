#!/usr/bin/env python3
"""ASAN/UBSAN checks of extracted callback gates, not physical suspend."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
rm_path = root / 'kernel-open/nvidia/nv-modeset-interface.c'
kms_path = root / 'src/nvidia-modeset/kapi/src/nvkms-kapi.c'
rm = rm_path.read_text()
kms = kms_path.read_text()
header = (root / 'kernel-open/common/inc/nv-modeset-interface.h').read_text()
rm_type = header[header.index('typedef struct {'):header.index('} nvidia_modeset_callbacks_t;') + len('} nvidia_modeset_callbacks_t;')]
header = (root / 'kernel-open/common/inc/nvkms-kapi.h').read_text()
kms_type = header[header.index('struct NvKmsKapiCallbacks {'):header.index('\n};', header.index('struct NvKmsKapiCallbacks {')) + 3]
setter = rm[rm.index('static int nvidia_modeset_set_callbacks('):rm.index('/* HANDOFF PM CALLBACK GUARD BEGIN */')]
guard = rm.split('/* HANDOFF PM CALLBACK GUARD BEGIN */')[1].split('/* HANDOFF PM CALLBACK GUARD END */')[0]
kms_guard = kms[kms.index('NvBool nvKmsKapiPrepareSuspend(void)'):kms.index('\nvoid nvKmsKapiSuspendResume')]
prefix = '''#include <assert.h>
#include <errno.h>
#include <stdlib.h>
#include <stdbool.h>
typedef bool NvBool;
typedef unsigned int NvU32;
typedef struct nv_gpu_info nv_gpu_info_t;
struct NvKmsKapiGpuInfo;
'''
main = '''
static int calls;
static NvBool refuse(void) { calls++; return false; }
static NvBool accept(void) { calls++; return true; }
int main(void) {
    nvidia_modeset_callbacks_t cb = {0};
    struct NvKmsKapiCallbacks kcb = {0};
    void *legacy = malloc(1);
    assert(legacy);
    assert(nvidia_modeset_legacy_set_callbacks(legacy) == -EOPNOTSUPP);
    free(legacy);
    assert(nvidia_modeset_prepare_suspend());
    assert(nvidia_modeset_set_callbacks(&cb) == -EINVAL);
    cb.prepare_suspend = refuse;
    assert(nvidia_modeset_set_callbacks(&cb) == 0);
    assert(!nvidia_modeset_prepare_suspend());
    assert(calls == 1);
    assert(nvidia_modeset_set_callbacks(&cb) == -EINVAL);
    cb.prepare_suspend = accept;
    assert(nvidia_modeset_prepare_suspend());
    assert(calls == 2);
    assert(nvidia_modeset_set_callbacks(NULL) == 0);
    assert(nvidia_modeset_prepare_suspend());
    assert(nvKmsKapiPrepareSuspend());
    pCallbacks = &kcb;
    assert(!nvKmsKapiPrepareSuspend());
    kcb.prepareSuspend = refuse;
    assert(!nvKmsKapiPrepareSuspend());
    kcb.prepareSuspend = accept;
    assert(nvKmsKapiPrepareSuspend());
    assert(calls == 4);
    return 0;
}
'''
source = prefix + rm_type + kms_type + '\nstatic const nvidia_modeset_callbacks_t *nv_modeset_callbacks;\nstatic const struct NvKmsKapiCallbacks *pCallbacks;\n' + setter + guard + kms_guard + main
with tempfile.TemporaryDirectory(prefix='nv-suspend-guard-') as tmp:
    path = Path(tmp)
    (path / 'test.c').write_text(source)
    command = ['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-O1', '-g', '-fsanitize=address,undefined', '-fno-sanitize-recover=all', str(path / 'test.c'), '-o', str(path / 'test')]
    subprocess.run(command, check=True)
    subprocess.run([str(path / 'test')], check=True)
print(json.dumps({'status': 'PASS', 'harness_sha256': hashlib.sha256(source.encode()).hexdigest(), 'rm_sha256': hashlib.sha256(rm.encode()).hexdigest(), 'kms_sha256': hashlib.sha256(kms.encode()).hexdigest(), 'scope': 'extracted callback gates and actual callback layouts; legacy undersized-table rejection, missing preflight, refusal/acceptance forwarding and unregister; no module load or physical suspend'}, indent=2))
