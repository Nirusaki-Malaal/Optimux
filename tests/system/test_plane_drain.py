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
        result = subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                                 '-Wno-unused-parameter', str(source), '-o', str(binary)],
                                capture_output=True, text=True)
        if result.returncode:
            raise AssertionError(result.stderr)
        subprocess.run([str(binary)], check=True, capture_output=True, text=True)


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
    if (prepare_failure && !planes_only) return -EDEADLK;
    *out=&atomic; return 0;
}
static int dmux_submit_prepared(struct dmux_drm_pins *p, int i,
    struct drm_atomic_commit *s, struct drm_crtc *crtc,
    const struct drm_handoff_admission *a, struct drm_crtc_commit **out) {
    assert(srcu==0); submit_count++;
    if (submit_count==fail_submit) return -ETIMEDOUT;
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
static void reset(void) { srcu=stage=submit_count=fail_submit=prepare_failure=missing_completion=stale_commit=0; }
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
    assert(dmux_submit_source_disable(&pins,&panel,&crtc,&ctx,&out,true)==-ENOTRECOVERABLE);
    assert(submit_count==1 && srcu==0);
    reset(); fail_submit=2;
    assert(dmux_submit_source_disable(&pins,&panel,&crtc,&ctx,&out,true)==-ENOTRECOVERABLE);
    assert(submit_count==2 && srcu==0);
    reset(); assert(dmux_submit_source_disable(&pins,&panel,&crtc,&ctx,&out,false)==0);
    assert(stage==4 && submit_count==1 && srcu==0);
    return 0;
}
'''
        compile_run(prefix, function, checks)


if __name__ == '__main__':
    unittest.main()
