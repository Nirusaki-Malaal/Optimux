#!/usr/bin/env python3
"""Verbatim NVKMS resume result and OS forwarding, with hardware doubles."""
from pathlib import Path
import hashlib
import json
import subprocess
import tempfile
import sys
root = Path(__file__).resolve().parents[2] / 'nvidia-driver-work'
paths = [root/'src/nvidia-modeset/src/nvkms.c', root/'kernel-open/nvidia-modeset/nvidia-modeset-linux.c', root/'src/nvidia-modeset/kapi/src/nvkms-kapi.c']
sources = [p.read_text() for p in paths]
functions = [sources[0].split('NvBool nvKmsResume(NvU32 gpuId)',1)[1].split('static void ServiceOneDeferredRequestFifo',1)[0], sources[1].split('static void nvkms_resume(NvU32 gpuId)',1)[1].split('static void nvkms_remove',1)[0], sources[2].split('void nvKmsKapiResumeComplete(NvBool restored)',1)[1].split('NvBool nvKmsKapiPrepareSuspend',1)[0]]
functions = ['NvBool nvKmsResume(NvU32 gpuId)'+functions[0], 'static void nvkms_resume(NvU32 gpuId)'+functions[1], 'void nvKmsKapiResumeComplete(NvBool restored)'+functions[2]]
prefix = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <string.h>
typedef bool NvBool;
typedef unsigned NvU32;
#define TRUE true
#define FALSE false
#define NV_FALSE false
#define EVO_LOG_INFO 0
struct evo { struct evo *next; void *modesetOwner; bool skipConsoleRestore, fail; };
typedef struct evo *NVDevEvoPtr;
static NVDevEvoPtr devices;
static unsigned suspendCounter;
static int resume_calls, enables, allocations, console, nvkms_lock, pm_unlocks, notifications;
static bool forwarded;
#define FOR_ALL_EVO_DEVS_SAFE(dev, tmp) for ((dev)=devices; (dev) && (((tmp)=(dev)->next), 1); (dev)=(tmp))
#define nvEvoLogDevDebug(...) ((void)0)
static bool nvResumeDevEvo(NVDevEvoPtr d) { assert(nvkms_lock == 1); resume_calls++; return !d->fail; }
static void nvDPSetAllowMultiStreaming(NVDevEvoPtr d, bool b) { (void)d; assert(b); enables++; }
static void EnableAndSetupVblankSyncObjectForAllOpens(NVDevEvoPtr d) { (void)d; }
static void AllocSurfaceCtxDmasForAllOpens(NVDevEvoPtr d) { (void)d; allocations++; }
static void RestoreConsole(NVDevEvoPtr d) { (void)d; console++; }
static void down(int *s) { assert(*s == 0); *s = 1; }
static void up(int *s) { assert(*s == 1); *s = 0; }
static void nvkms_write_unlock_pm_lock(void) { assert(nvkms_lock == 0); pm_unlocks++; }
static void nvKmsKapiSuspendResume(NvBool suspend) { assert(!suspend && nvkms_lock == 0); notifications++; }
static void finished(NvBool restored) { assert(notifications == 1 && nvkms_lock == 0); forwarded = restored; }
static const struct { void (*resumeComplete)(NvBool); } callbacks = { finished };
static const typeof(callbacks) *pCallbacks = &callbacks;
'''
main = r'''
int main(void) {
 struct evo a = {0}, b = {0};
 a.next = &b; devices = &a; suspendCounter = 1; a.fail = true;
 nvkms_resume(0);
 assert(!forwarded && suspendCounter == 0);
 assert(resume_calls == 2 && allocations == 1 && enables == 1 && console == 1);
 assert(pm_unlocks == 1);
 a.fail = false; suspendCounter = 1;
 notifications = 0; forwarded = false;
 nvkms_resume(1);
 assert(forwarded && suspendCounter == 0 && resume_calls == 4);
 assert(allocations == 3 && enables == 3 && pm_unlocks == 1);
 /* Inner resume does no restoration. DRM's independent depth check keeps
  * publication closed until its matching outer notification also arrives.
  */
 suspendCounter = 2; notifications = 0;
 nvkms_resume(1);
 assert(forwarded && suspendCounter == 1 && resume_calls == 4);
 pCallbacks = NULL;
 nvKmsKapiResumeComplete(false);
 return 0;
}
'''
# Place definition before OS wrapper calls it.
harness = prefix + functions[0] + functions[2] + functions[1] + main
with tempfile.TemporaryDirectory(prefix='nv-resume-result-') as tmp:
 p = Path(tmp); (p/'test.c').write_text(harness)
 subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-O1','-g','-fsanitize=address,undefined','-fno-sanitize-recover=all',str(p/'test.c'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test')],check=True)
 if '--negative-controls' in sys.argv:
  for name, old, new in [('ignore-restore-failure', 'restored = FALSE;', 'restored = TRUE;'), ('ignore-forwarded-result', 'nvKmsKapiResumeComplete(restored);', 'nvKmsKapiResumeComplete(true);')]:
   assert old in harness, name
   mutated = harness.replace(old, new)
   (p/'test.c').write_text(mutated)
   subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-Wno-unused-but-set-variable','-O1','-g','-fsanitize=address,undefined','-fno-sanitize-recover=all',str(p/'test.c'),'-o',str(p/'test')],check=True)
   failed = subprocess.run([str(p/'test')],capture_output=True,text=True)
   assert failed.returncode != 0 and 'Assertion' in failed.stderr, (name, failed.returncode, failed.stderr)

print(json.dumps({'status':'PASS','negative_controls':2 if '--negative-controls' in sys.argv else 0,'sources':{str(p):hashlib.sha256(s.encode()).hexdigest() for p,s in zip(paths,sources)},'functions_sha256':hashlib.sha256(''.join(functions).encode()).hexdigest(),'harness_sha256':hashlib.sha256(harness.encode()).hexdigest(),'scope':'verbatim NVKMS restore iteration, OS locking/forwarding, and KAPI completion; EVO hardware methods and callback receiver doubled; not hardware suspend or upstream reproduction'},indent=2))
