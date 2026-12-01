"""Compile production C paths with hardware doubles, without driving a GPU."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
NV = ROOT/'components/drivers/nvidia/overrides/kernel-open/nvidia-drm/nvidia-drm-modeset.c'
CORE = ROOT/'components/kernel/handoff/core/dmux_drm.c'


def compile_run(prefix, function, checks):
    with tempfile.TemporaryDirectory(prefix='optimux-drain-test-') as folder:
        source = Path(folder)/'test.c'
        binary = Path(folder)/'test'
        source.write_text(prefix + '\n' + function + '\n' + checks)
        result = subprocess.run(['cc', '-std=gnu11', '-pthread', '-Wall', '-Wextra', '-Werror',
                                 '-Wno-unused-parameter', '-Wno-unused-function', str(source), '-o', str(binary)],
                                capture_output=True, text=True)
        if result.returncode:
            raise AssertionError(result.stderr)
        executed = subprocess.run([str(binary)], capture_output=True, text=True)
        if executed.returncode:
            raise AssertionError(executed.stderr)


class PlaneDrainTests(unittest.TestCase):
    def test_nvidia_scanout_admission(self):
        text = NV.read_text()
        function = text[text.index('int nv_drm_handoff_check_scanout('):text.index('\nint nv_drm_atomic_commit_guarded(')]
        prefix = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <errno.h>
#define DRM_MODE_CONNECTOR_eDP 14
#define DRM_PLANE_TYPE_PRIMARY 0
#define DRM_PLANE_TYPE_CURSOR 2
struct drm_framebuffer { int id; };
struct drm_crtc;
struct drm_plane { unsigned mask; int type; };
struct drm_connector { unsigned mask; int connector_type; };
struct drm_crtc_state {
    bool active, enable, mode_changed, active_changed, connectors_changed;
    void *event, *mode_blob;
    unsigned plane_mask, connector_mask;
};
struct drm_crtc { struct drm_plane *primary; };
struct drm_plane_state { struct drm_crtc *crtc; struct drm_framebuffer *fb; };
struct drm_connector_state { struct drm_crtc *crtc; };
typedef struct {
    struct drm_crtc *crtc;
    struct drm_plane *plane;
    struct drm_connector *connector;
    struct drm_crtc_state old, next;
    struct drm_plane_state old_plane, next_plane;
    struct drm_connector_state old_connector, next_connector;
} nv_drm_atomic_state_base_t;
#define for_each_oldnew_crtc_in_state(s,c,o,n,i) \
    for ((i)=0; (i)<1 && (((c)=(s)->crtc),((o)=&(s)->old),((n)=&(s)->next),1); (i)++)
#define for_each_oldnew_plane_in_state(s,p,o,n,i) \
    for ((i)=0; (i)<1 && (((p)=(s)->plane),((o)=&(s)->old_plane),((n)=&(s)->next_plane),1); (i)++)
#define for_each_oldnew_connector_in_state(s,c,o,n,i) \
    for ((i)=0; (i)<1 && (((c)=(s)->connector),((o)=&(s)->old_connector),((n)=&(s)->next_connector),1); (i)++)
#define drm_plane_mask(p) ((p)->mask)
#define drm_connector_mask(c) ((c)->mask)
#define drm_atomic_get_new_crtc_state(s,c) (&(s)->next)
'''
        checks = r'''
int main(void) {
    struct drm_framebuffer fb = {1}, wrong = {2};
    struct drm_plane plane = {1, DRM_PLANE_TYPE_PRIMARY};
    struct drm_connector panel = {1, DRM_MODE_CONNECTOR_eDP};
    struct drm_crtc crtc = {&plane};
    int mode;
    nv_drm_atomic_state_base_t drain = {
        .crtc=&crtc, .plane=&plane, .connector=&panel,
        .old={.active=true,.enable=true,.mode_blob=&mode,.plane_mask=1,.connector_mask=1},
        .next={.active=true,.enable=true,.mode_blob=&mode,.plane_mask=0,.connector_mask=1},
        .old_plane={&crtc,&fb}, .next_plane={0},
        .old_connector={&crtc}, .next_connector={&crtc},
    }, changed;
    assert(nv_drm_handoff_check_scanout(&drain,&fb)==0);
    assert(nv_drm_handoff_check_scanout(&drain,&wrong)==-EINVAL);
    changed=drain; changed.next.mode_changed=true;
    assert(nv_drm_handoff_check_scanout(&changed,&fb)==-EINVAL);
    changed=drain; changed.next.active_changed=true;
    assert(nv_drm_handoff_check_scanout(&changed,&fb)==-EINVAL);
    changed=drain; changed.next.mode_blob=NULL;
    assert(nv_drm_handoff_check_scanout(&changed,&fb)==-EINVAL);
    changed=drain; changed.next.connector_mask=3;
    assert(nv_drm_handoff_check_scanout(&changed,&fb)==-EINVAL);
    changed=drain; changed.next_plane.crtc=&crtc;
    assert(nv_drm_handoff_check_scanout(&changed,&fb)==-EINVAL);
    changed=drain; changed.next_plane.fb=&fb;
    assert(nv_drm_handoff_check_scanout(&changed,&fb)==-EINVAL);
    changed=drain; changed.next=(struct drm_crtc_state){0}; changed.next_connector.crtc=NULL;
    assert(nv_drm_handoff_check_scanout(&changed,&fb)==0);
    changed.old.plane_mask=0; changed.old_plane=(struct drm_plane_state){0};
    assert(nv_drm_handoff_check_scanout(&changed,&fb)==0);
    changed=drain; changed.old=(struct drm_crtc_state){0};
    changed.old_plane=(struct drm_plane_state){0}; changed.old_connector.crtc=NULL;
    changed.next.plane_mask=1; changed.next_plane=(struct drm_plane_state){&crtc,&fb};
    assert(nv_drm_handoff_check_scanout(&changed,&fb)==0);
    assert(nv_drm_handoff_check_scanout(&changed,&wrong)==-EINVAL);
    return 0;
}
'''
        compile_run(prefix, function, checks)

    def test_detach_callback_and_idle_retirement_are_idempotent(self):
        text = NV.read_text()
        function = text[text.index('static void __nv_drm_handle_flip_event('):text.index('/* UNRESERVED PUBLICATION BEGIN:')]
        prefix = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <pthread.h>
#include <stdatomic.h>
#define CONFIG_DRM_DMUX_AUTH_EPOCH 1
#define READ_ONCE(x) __atomic_load_n(&(x),__ATOMIC_RELAXED)
#define likely(x) (x)
#define spin_lock(p) pthread_mutex_lock(p)
#define spin_unlock(p) pthread_mutex_unlock(p)
struct list { void *item; };
struct nv_drm_flip { void *event; struct list deferred_flip_list, list_entry; };
struct drm_crtc_state { unsigned plane_mask; };
struct nv_drm_device;
struct drm_device { pthread_mutex_t event_lock; struct nv_drm_device *private; };
struct drm_crtc { struct drm_device *dev; struct drm_crtc_state *state; };
struct nv_drm_crtc { struct drm_crtc base; pthread_mutex_t flip_list_lock; struct list flip_list; unsigned head; };
struct nv_drm_device { unsigned handoff_borrowers; unsigned long handoff_idle_heads; int flip_event_wq; };
static bool test_bit(unsigned i,unsigned long *p) { return (__atomic_load_n(p,__ATOMIC_RELAXED)&(1UL<<i))!=0; }
static atomic_int sends, frees, warnings, puts;
static bool nv_drm_vblank_module_param=true;
static struct nv_drm_device *to_nv_device(struct drm_device *d) { return d->private; }
static bool list_empty(struct list *l) { return !l->item; }
static struct nv_drm_flip *nv_drm_crtc_dequeue_flip(struct nv_drm_crtc *c) {
    spin_lock(&c->flip_list_lock);
    struct nv_drm_flip *flip=c->flip_list.item;
    c->flip_list.item=NULL;
    if (!flip) atomic_fetch_add(&warnings,1);
    spin_unlock(&c->flip_list_lock);
    return flip;
}
static void nv_drm_crtc_send_vblank_event(struct drm_crtc *c, void *event) { assert(event); atomic_fetch_add(&sends,1); }
static void drm_crtc_vblank_put(struct drm_crtc *c) { atomic_fetch_add(&puts,1); }
static void nv_drm_free(void *f) { if(f) assert(atomic_fetch_add(&frees,1)==0); }
static void wake_up_all(int *q) {}
static void list_del(struct list *l) {}
#define list_for_each_entry_safe(p,n,h,m) for((p)=NULL,(n)=NULL; (p)!=NULL; (p)=(n))
'''
        checks = r'''
static pthread_barrier_t barrier;
static void *race(void *data) {
    pthread_barrier_wait(&barrier);
    __nv_drm_handle_flip_event(data);
    return NULL;
}
int main(void) {
    struct nv_drm_device nv={.handoff_borrowers=1,.handoff_idle_heads=1};
    struct drm_device dev={.event_lock=PTHREAD_MUTEX_INITIALIZER,.private=&nv};
    struct drm_crtc_state state={.plane_mask=0};
    struct nv_drm_crtc crtc={.base={&dev,&state},.flip_list_lock=PTHREAD_MUTEX_INITIALIZER};
    struct nv_drm_flip flip={.event=(void*)1};
    for(int i=0;i<200;i++) {
        sends=frees=warnings=puts=0;
        crtc.flip_list.item=&flip;
        pthread_barrier_init(&barrier,NULL,2);
        pthread_t a,b;
        assert(!pthread_create(&a,NULL,race,&crtc));
        assert(!pthread_create(&b,NULL,race,&crtc));
        pthread_join(a,NULL); pthread_join(b,NULL);
        pthread_barrier_destroy(&barrier);
        assert(sends==1 && frees==1 && puts==1 && warnings==0);
    }
    /* Both deterministic completion orders have the same single-owner result. */
    sends=frees=warnings=puts=0;crtc.flip_list.item=&flip;
    __nv_drm_handle_flip_event(&crtc);__nv_drm_handle_flip_event(&crtc);
    assert(sends==1 && frees==1 && puts==1 && warnings==0);
    nv.handoff_borrowers=0;
    __nv_drm_handle_flip_event(&crtc);assert(warnings==0);
    /* Publishing an active plane clears the hardware-idle marker. */
    nv.handoff_idle_heads=0;state.plane_mask=1;
    __nv_drm_handle_flip_event(&crtc);assert(warnings==1);
    state.plane_mask=0;
    __nv_drm_handle_flip_event(&crtc);assert(warnings==2);
    return 0;
}
'''
        compile_run(prefix, function, checks)

    def test_nvkms_idle_query_fails_closed(self):
        path = ROOT/'components/drivers/nvidia/overrides/src/nvidia-modeset/kapi/src/nvkms-kapi.c'
        text = path.read_text()
        function = text[text.index('static NvBool GetFlipPendingStatus('):text.index('static NvBool ApplyModeSetConfig(')]
        prefix = r'''
#include <assert.h>
#include <stddef.h>
#include <stdbool.h>
typedef bool NvBool;
typedef unsigned NvU32;
#define NV_TRUE true
#define NV_FALSE false
#define NVKMS_KAPI_LAYER_PRIMARY_IDX 0
#define NVKMS_IOCTL_IDLE_BASE_CHANNEL 1
#define ARRAY_LEN(a) (sizeof(a)/sizeof((a)[0]))
struct NvKmsKapiDevice { unsigned numHeads, hKmsDevice; void *pKmsOpen; };
struct NvKmsIdleBaseChannelParams {
    struct { unsigned deviceHandle, subDevicesPerHead[4]; } request;
    struct { unsigned stopSubDevicesPerHead[4]; } reply;
};
static unsigned calls, requested_head, stopped_mask;
static bool query_success=true;
static bool nvkms_ioctl_from_kapi(void *open, unsigned command, void *data, size_t size) {
    struct NvKmsIdleBaseChannelParams *p=data;
    calls++;
    assert(open==(void*)1 && command==NVKMS_IOCTL_IDLE_BASE_CHANNEL);
    assert(size==sizeof(*p) && p->request.deviceHandle==42);
    for(unsigned i=0;i<4;i++) assert(p->request.subDevicesPerHead[i]==(i==requested_head?1U:0U));
    p->reply.stopSubDevicesPerHead[requested_head]=stopped_mask;
    return query_success;
}
'''
        checks = r'''
int main(void) {
    struct NvKmsKapiDevice dev={4,42,(void*)1};
    bool pending=false;
    requested_head=2;
    assert(GetFlipPendingStatus(&dev,2,0,&pending) && !pending && calls==1);
    stopped_mask=1;
    assert(GetFlipPendingStatus(&dev,2,0,&pending) && pending && calls==2);
    query_success=false; pending=false;
    assert(!GetFlipPendingStatus(&dev,2,0,&pending) && pending && calls==3);
    assert(!GetFlipPendingStatus(&dev,4,0,&pending) && pending && calls==3);
    assert(!GetFlipPendingStatus(&dev,2,1,&pending) && pending && calls==3);
    assert(!GetFlipPendingStatus(NULL,2,0,&pending) && pending && calls==3);
    assert(!GetFlipPendingStatus(&dev,2,0,NULL) && calls==3);
    return 0;
}
'''
        compile_run(prefix, function, checks)

    def test_drain_completion_precedes_head_disable(self):
        text = CORE.read_text()
        function = text[text.index('static int dmux_submit_source_disable('):text.index('\nint dmux_drm_submit_source_disable(')]
        prefix = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <errno.h>
#define IS_ENABLED(x) 1
struct drm_device { int id; };
struct drm_connector { unsigned mask; };
struct drm_crtc_commit { bool flip_done, hw_done, cleanup_done; };
struct drm_crtc_state { struct drm_crtc_commit *commit; bool active, enable; unsigned plane_mask, connector_mask; };
struct drm_crtc { struct drm_device *dev; struct drm_crtc_state *state; };
struct drm_modeset_acquire_ctx { int id; };
struct drm_atomic_commit { int id; };
struct dmux_drm_pins { struct { struct drm_device *dev; } endpoint[2]; void *registered[2], *unresolved_commit, *unresolved_switch; };
struct dmux_disable_admission { struct dmux_drm_pins *pins; };
struct drm_handoff_admission { int (*enter)(void *); void (*leave)(void *); void *data; };
static int dmux_disable_enter(void *p) { return 0; }
static void dmux_disable_leave(void *p) {}
static bool completion_done(bool *p) { return *p; }
static unsigned drm_connector_mask(struct drm_connector *p) { return p->mask; }
static int srcu, stage, submit_count, fail_submit, prepare_failure, missing_completion, stale_commit;
static int failure_errno, busy_forever, locks_dropped, replace_commit;
static unsigned long jiffies;
#define msecs_to_jiffies(x) (x)
#define time_before(a,b) ((a)<(b))
#define pr_err(...) ((void)0)
#define pr_info(...) ((void)0)
static void drm_atomic_commit_put(struct drm_atomic_commit *s) {}
static void drm_modeset_drop_locks(struct drm_modeset_acquire_ctx *c) { locks_dropped++; stage=2; }
static void usleep_range(unsigned a, unsigned b) { jiffies+=100; }
static int drm_modeset_backoff(struct drm_modeset_acquire_ctx *c) { drm_modeset_drop_locks(c); jiffies+=100; return 0; }
static struct drm_atomic_commit atomic;
static struct drm_crtc_commit drain_commit, disable_commit;
static bool drm_dev_enter(struct drm_device *d, int *idx) { *idx=1; srcu++; return true; }
static void drm_dev_exit(int idx) { srcu--; }
static void drm_crtc_commit_put(struct drm_crtc_commit *c) {}
static int dmux_prepare_source(struct dmux_drm_pins *p, struct drm_connector *c,
    struct drm_crtc *crtc, struct drm_modeset_acquire_ctx *ctx,
    struct drm_atomic_commit **out, bool planes_only, bool drained) {
    assert(srcu==1);
    if (planes_only) { assert(stage==0); assert(!drained); stage=1; }
    else { assert(stage==0 || stage==2); assert(drained==(stage==2)); stage=3; }
    if (prepare_failure && !planes_only) { prepare_failure--; return -EDEADLK; }
    if (replace_commit && drained && locks_dropped) crtc->state->commit=NULL;
    *out=&atomic; return 0;
}
static int dmux_submit_prepared(struct dmux_drm_pins *p, int i,
    struct drm_atomic_commit *s, struct drm_crtc *crtc,
    const struct drm_handoff_admission *a, struct drm_crtc_commit **out) {
    assert(srcu==0); submit_count++;
    if (submit_count==fail_submit) return failure_errno;
    if (busy_forever && stage==3) return -EBUSY;
    if (stage==1) {
        stage=2;
        drain_commit=(struct drm_crtc_commit){!missing_completion,true,true};
        *out=&drain_commit;
        *crtc->state=(struct drm_crtc_state){stale_commit?NULL:&drain_commit,true,true,0,1};
    } else { assert(stage==3); stage=4; *out=&disable_commit; }
    return 0;
}
'''
        checks = r'''
static void reset(void) {
    srcu=stage=submit_count=fail_submit=prepare_failure=missing_completion=stale_commit=0;
    busy_forever=locks_dropped=replace_commit=0; jiffies=0; failure_errno=-ETIMEDOUT;
}
int main(void) {
    struct drm_device dev={1}; struct drm_connector panel={1};
    struct drm_crtc_state state={0}; struct drm_crtc crtc={&dev,&state};
    struct dmux_drm_pins pins={.endpoint={{&dev},{NULL}},.registered={(void*)1,(void*)1}};
    struct drm_modeset_acquire_ctx ctx={0}; struct drm_crtc_commit *out;
    reset(); assert(dmux_submit_source_disable(&pins,&panel,&crtc,&ctx,&out,true)==0);
    assert(stage==4 && submit_count==2 && out==&disable_commit && srcu==0);
    reset(); fail_submit=1;
    assert(dmux_submit_source_disable(&pins,&panel,&crtc,&ctx,&out,true)==-ETIMEDOUT);
    assert(stage==1 && submit_count==1 && out==NULL && srcu==0);
    reset(); missing_completion=1;
    assert(dmux_submit_source_disable(&pins,&panel,&crtc,&ctx,&out,true)==-ENOTRECOVERABLE);
    assert(stage==2 && submit_count==1 && out==NULL);
    reset(); stale_commit=1;
    assert(dmux_submit_source_disable(&pins,&panel,&crtc,&ctx,&out,true)==-ENOTRECOVERABLE);
    assert(stage==2 && submit_count==1);
    reset(); prepare_failure=1;
    assert(dmux_submit_source_disable(&pins,&panel,&crtc,&ctx,&out,true)==0);
    assert(submit_count==2 && locks_dropped==1 && srcu==0);
    reset(); fail_submit=2;
    assert(dmux_submit_source_disable(&pins,&panel,&crtc,&ctx,&out,true)==-ENOTRECOVERABLE);
    assert(submit_count==2 && srcu==0);
    reset(); fail_submit=2; failure_errno=-EAGAIN;
    assert(dmux_submit_source_disable(&pins,&panel,&crtc,&ctx,&out,true)==0);
    assert(submit_count==3 && locks_dropped==1 && stage==4 && srcu==0);
    reset(); fail_submit=2; failure_errno=-EBUSY;
    assert(dmux_submit_source_disable(&pins,&panel,&crtc,&ctx,&out,true)==0);
    assert(submit_count==3 && locks_dropped==1 && stage==4);
    reset(); fail_submit=2; failure_errno=-EAGAIN; replace_commit=1;
    assert(dmux_submit_source_disable(&pins,&panel,&crtc,&ctx,&out,true)==-ENOTRECOVERABLE);
    assert(submit_count==2 && locks_dropped==1 && out==NULL);
    reset(); busy_forever=1;
    assert(dmux_submit_source_disable(&pins,&panel,&crtc,&ctx,&out,true)==-ENOTRECOVERABLE);
    assert(submit_count>2 && submit_count<=20 && jiffies>=1000 && out==NULL);
    reset(); assert(dmux_submit_source_disable(&pins,&panel,&crtc,&ctx,&out,false)==0);
    assert(stage==4 && submit_count==1 && srcu==0);
    return 0;
}
'''
        compile_run(prefix, function, checks)


if __name__ == '__main__':
    unittest.main()
