#!/usr/bin/env python3
"""Exercise actual NVRM PCI PM bodies with explicit hardware boundary doubles."""
from pathlib import Path
import hashlib
import json
import subprocess
import tempfile
root = Path(__file__).resolve().parents[2]
path = root / 'nvidia-driver-work/kernel-open/nvidia/nv.c'
source = path.read_text()
start = source.index('static NV_STATUS\nnvidia_suspend(')
end = source.index('static NV_STATUS\nnv_resume_devices(', start)
bodies = source[start:end]
start = source.index('static NV_STATUS\nnv_resume_devices(')
end = source.index('NV_STATUS\nnv_set_system_power_state(', start)
bodies += source[start:end]
start = source.index('int nv_pmops_suspend(')
end = source.index('int nv_pmops_poweroff(', start)
bodies += source[start:end]
prefix = r'''
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
typedef int NV_STATUS;
typedef int nv_pm_action_t;
typedef int nv_pm_action_depth_t;
#define NV_PM_ACTION_DEPTH_MODESET 1
#define NV_PM_ACTION_DEPTH_UVM 2
#define NV_PM_ACTION_DEPTH_FULL 3
#define NV_DBG_WARNINGS 0
#define WARN_ON(condition) ((void)(condition))
#define nv_printf(...) ((void)0)
typedef bool NvBool;
#define NV_TRUE true
#define NV_FALSE false
#define NV_OK 0
#define NV_ERR_NOT_SUPPORTED 1
#define NV_ERR_STATE_IN_USE 2
#define NV_PM_ACTION_STANDBY 1
#define NV_PM_ACTION_HIBERNATE 2
#define NV_PM_ACTION_RESUME 3
#define NV_FLAG_INITIALIZED 1
#define NV_FLAG_PERSISTENT_SW_STATE 2
#define NV_FLAG_SUSPENDED 4
#define NV_DBG_ERRORS 0
#define NV_DEV_PRINTF(...) ((void)0)
typedef struct {
 unsigned flags, gpu_id;
 bool is_pm_unsupported, preserve_vidmem_allocations, d0_state_in_suspend;
} nv_state_t;
typedef struct nv_linux_state { nv_state_t nv; unsigned suspend_count; int ldata_lock; struct nv_linux_state *next; struct device *dev; } nv_linux_state_t;
struct device { nv_linux_state_t *nvl; };
struct pci_dev { struct device dev; };
#define NV_STATE_PTR(nvl) (&(nvl)->nv)
static bool dev_is_pci(struct device *d) { (void)d; return true; }
static struct pci_dev *to_pci_dev(struct device *d) { return (struct pci_dev *)d; }
static nv_linux_state_t *pci_get_drvdata(struct pci_dev *d) { return d->dev.nvl; }
static nv_linux_state_t *dev_get_drvdata(struct device *d) { return d->nvl; }
static void pci_save_state(struct pci_dev *d) { (void)d; }
static void down(int *sem) { assert(*sem == 0); *sem = 1; }
static void up(int *sem) { assert(*sem == 1); *sem = 0; }
static bool nv_dev_needs_vidmem_preservation(nv_state_t *n) { (void)n; return true; }
/* All methods below are hardware/callback doubles. The tested control flow
 * and flags/counters above them are the verbatim PCI NVRM PM implementation.
 */
static bool allow, gate_closed;
static int suspend_error, resume_error, pending, preflights, off, on;
static nv_linux_state_t *nv_linux_devices;
static int devices_lock, preempt_error, uvm_error;
#define LOCK_NV_LINUX_DEVICES() down(&devices_lock)
#define UNLOCK_NV_LINUX_DEVICES() up(&devices_lock)
static NV_STATUS nv_preempt_user_channels(nv_state_t *n) { (void)n; return preempt_error; }
static NV_STATUS nv_restore_user_channels(nv_state_t *n) { (void)n; return NV_OK; }
static NV_STATUS nv_uvm_suspend(void) { return uvm_error; }
static NV_STATUS nv_uvm_resume(void) { return NV_OK; }
static bool nvidia_modeset_prepare_suspend(void) {
 preflights++;
 if (!allow) return false;
 gate_closed = true;
 return true;
}
static void nvidia_modeset_suspend(unsigned id) {
 (void)id; assert(gate_closed); pending++;
}
static void nvidia_modeset_resume(unsigned id) {
 (void)id; assert(pending > 0);
 if (--pending == 0) gate_closed = false;
}
static NV_STATUS nv_power_management(nv_state_t *n, nv_pm_action_t action) {
 (void)n; assert(gate_closed);
 if (action == NV_PM_ACTION_RESUME) { on++; return resume_error; }
 off++; return suspend_error;
}
'''
main = r'''
static nv_linux_state_t state;
static struct pci_dev pci;
static void reset(void) {
 memset(&state, 0, sizeof(state));
 state.nv.flags = NV_FLAG_INITIALIZED;
 state.nv.gpu_id = 1;
 pci.dev.nvl = &state; state.dev = &pci.dev;
 allow = true; gate_closed = false;
 nv_linux_devices = &state; devices_lock = preempt_error = uvm_error = 0;
 suspend_error = resume_error = pending = preflights = off = on = 0;
}
int main(void) {
 /* Refused preflight: the wrapper's resume must have no side effects. */
 reset(); allow = false;
 assert(nv_pmops_suspend(&pci.dev) == -EIO);
 assert(preflights == 1 && off == 0 && on == 0 && pending == 0 && !gate_closed);
 assert(!(state.nv.flags & NV_FLAG_SUSPENDED));
 /* Failed hardware suspend with successful recovery balances the callbacks. */
 reset(); suspend_error = 99;
 assert(nv_pmops_suspend(&pci.dev) == -EIO);
 assert(off == 1 && on == 1 && pending == 0 && !gate_closed);
 assert(!(state.nv.flags & NV_FLAG_SUSPENDED));
 /* Recovery failure holds the gate and suspended flag until retry succeeds. */
 reset(); suspend_error = 99; resume_error = 98;
 assert(nv_pmops_freeze(&pci.dev) == -EIO);
 assert(off == 1 && on == 1 && pending == 1 && gate_closed);
 assert(state.nv.flags & NV_FLAG_SUSPENDED);
 resume_error = 0;
 assert(nv_pmops_restore(&pci.dev) == 0);
 assert(on == 2 && pending == 0 && !gate_closed);
 /* Nested per-device suspend requires matching resumes; no extra preflight. */
 reset();
 assert(nv_pmops_suspend(&pci.dev) == 0);
 assert(nv_pmops_suspend(&pci.dev) == 0);
 assert(preflights == 1 && off == 1 && pending == 1 && state.suspend_count == 1);
 assert(nv_pmops_resume(&pci.dev) == 0);
 assert(on == 0 && pending == 1 && gate_closed);
 assert(nv_pmops_resume(&pci.dev) == 0);
 assert(on == 1 && pending == 0 && !gate_closed);
 /* Unsupported and uninitialized devices never close a gate. */
 reset(); state.nv.is_pm_unsupported = true;
 assert(nv_pmops_suspend(&pci.dev) == -EIO);
 assert(preflights == 0 && !gate_closed);
 reset(); state.nv.flags = 0;
 assert(nv_pmops_suspend(&pci.dev) == 0);
 assert(preflights == 0 && off == 0 && pending == 0);
 /* Preservation interface rejection occurs before handoff admission. */
 reset(); state.nv.preserve_vidmem_allocations = true;
 assert(nv_pmops_suspend(&pci.dev) == -EIO);
 assert(preflights == 0 && !gate_closed);
 /* Successful hibernate freeze, thaw no-op, then restore. */
 reset();
 assert(nv_pmops_freeze(&pci.dev) == 0);
 assert(nv_pmops_thaw(&pci.dev) == 0);
 assert(gate_closed && pending == 1);
 assert(nv_pmops_restore(&pci.dev) == 0);
 assert(!gate_closed && pending == 0 && state.ldata_lock == 0);
 /* Procfs global preemption and UVM aborts balance only the global callback. */
 reset(); preempt_error = 97;
 assert(nv_suspend_devices(NV_PM_ACTION_STANDBY, NV_PM_ACTION_DEPTH_FULL) == 97);
 assert(pending == 0 && !gate_closed && off == 0 && devices_lock == 0);
 reset(); uvm_error = 96;
 assert(nv_suspend_devices(NV_PM_ACTION_STANDBY, NV_PM_ACTION_DEPTH_FULL) == 96);
 assert(pending == 0 && !gate_closed && off == 0 && devices_lock == 0);
 /* A procfs per-device failure balances both callbacks after successful recovery. */
 reset(); suspend_error = 99;
 assert(nv_suspend_devices(NV_PM_ACTION_STANDBY, NV_PM_ACTION_DEPTH_FULL) == 99);
 assert(pending == 0 && !gate_closed && off == 1 && on == 1);
 /* A failed recovery must retain the unresolved per-device reservation. The
  * current global resume path returns NV_OK despite that error, a limitation
  * of its existing status handling, not physical upstream reproduction.
  */
 reset();
 assert(nv_suspend_devices(NV_PM_ACTION_STANDBY, NV_PM_ACTION_DEPTH_FULL) == 0);
 assert(pending == 2 && gate_closed);
 resume_error = 98;
 assert(nv_resume_devices(NV_PM_ACTION_RESUME, NV_PM_ACTION_DEPTH_FULL) == NV_OK);
 assert(pending == 1 && gate_closed && (state.nv.flags & NV_FLAG_SUSPENDED));
 /* Partial-depth transactions also have one matching global resume. */
 reset();
 assert(nv_suspend_devices(NV_PM_ACTION_STANDBY, NV_PM_ACTION_DEPTH_MODESET) == 0);
 assert(pending == 1 && off == 0);
 assert(nv_resume_devices(NV_PM_ACTION_RESUME, NV_PM_ACTION_DEPTH_MODESET) == 0);
 assert(pending == 0 && !gate_closed);
 reset();
 assert(nv_suspend_devices(NV_PM_ACTION_STANDBY, NV_PM_ACTION_DEPTH_UVM) == 0);
 assert(pending == 1 && off == 0);
 assert(nv_resume_devices(NV_PM_ACTION_RESUME, NV_PM_ACTION_DEPTH_UVM) == 0);
 assert(pending == 0 && !gate_closed);
 puts("PASS: 14 PCI/procfs PM control-flow scenarios");
 return 0;
}
'''
harness = prefix + bodies + main
with tempfile.TemporaryDirectory(prefix='nv-pm-paths-') as tmp:
 p = Path(tmp)
 (p / 'test.c').write_text(harness)
 command = ['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter', '-O1', '-g', '-fsanitize=address,undefined', '-fno-sanitize-recover=all', str(p/'test.c'), '-o', str(p/'test')]
 subprocess.run(command, check=True)
 result = subprocess.check_output([str(p/'test')], text=True)
print(json.dumps({'status':'PASS', 'output':result.strip(), 'source':str(path), 'source_sha256':hashlib.sha256(source.encode()).hexdigest(), 'bodies_sha256':hashlib.sha256(bodies.encode()).hexdigest(), 'harness_sha256':hashlib.sha256(harness.encode()).hexdigest(), 'scope':'actual PCI NVRM suspend/resume and PMops bodies under ASAN/UBSAN; hardware/callback doubles; includes procfs global paths; excludes Tegra GenPD; no physical suspend or upstream bug reproduction'}, indent=2))
