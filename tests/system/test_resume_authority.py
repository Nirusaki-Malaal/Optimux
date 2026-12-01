"""Production kernel resume paths compiled with explicit device/firmware doubles."""
from pathlib import Path
import unittest
from test_plane_drain import compile_run

ROOT = Path(__file__).resolve().parents[2]
CORE = ROOT/'components/kernel/handoff/core'


class ResumeAuthorityTests(unittest.TestCase):
    def test_new_owner_requires_matching_devices_and_observed_route(self):
        text = (CORE/'dmux_phn16_provider.c').read_text()
        function = text[text.index('int dmux_phn16_provider_reauthorize('):text.index('EXPORT_SYMBOL_GPL(dmux_phn16_provider_reauthorize);')]
        prefix = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <errno.h>
#define PHN16_DRAIN_MS 3000
struct dmux_drm_owner { int pair, refs; };
struct drm_device { int id; };
struct drm_connector { struct drm_device *dev; };
struct dmux_drm_pins { int unused; };
struct dmux_phn16_scanout { void *fb; };
enum dmux_route { DMUX_UNKNOWN,DMUX_A,DMUX_B };
struct route { bool uncertain, intel_aux_held; struct drm_connector *intel_panel,*nv_panel; };
struct dmux_phn16_provider { struct dmux_drm_owner *owner; struct route route; };
static int pins_get,pins_put,query_error,pin_error,owner_get,owner_put;
static bool observed;
static struct dmux_drm_pins pins;
static bool dmux_drm_owner_same_devices(struct dmux_drm_owner *a,struct dmux_drm_owner *b) { return a->pair==b->pair; }
static int dmux_drm_registered_pins_get(struct dmux_drm_owner *o,struct drm_device *a,void *fa,struct drm_device *b,void *fb,struct dmux_drm_pins **out) {
    assert(fa && fb && a!=b);pins_get++;if(pin_error)return pin_error;*out=&pins;return 0;
}
static int dmux_drm_wait_panel_route(struct dmux_drm_pins *p,struct route *r,bool *discrete,unsigned timeout) { assert(p==&pins && timeout==3000);*discrete=observed;return query_error; }
static void dmux_drm_pins_put(struct dmux_drm_pins *p) { assert(p==&pins);pins_put++; }
static void dmux_drm_owner_get(struct dmux_drm_owner *o) { o->refs++;owner_get++; }
static void dmux_drm_owner_put(struct dmux_drm_owner *o) { o->refs--;owner_put++; }
'''
        checks = r'''
int main(void) {
    struct drm_device a={1},b={2};struct drm_connector intel={&a},nv={&b};
    struct dmux_drm_owner old={1,1},fresh={1,1},wrong={2,1};
    struct dmux_phn16_provider p={&old,{false,true,&intel,&nv}};
    struct dmux_phn16_scanout frames[2]={{(void*)1},{(void*)2}};
    observed=true;
    assert(dmux_phn16_provider_reauthorize(&p,&wrong,frames,DMUX_B)==-EINVAL && pins_get==0);
    p.route.uncertain=true;
    assert(dmux_phn16_provider_reauthorize(&p,&fresh,frames,DMUX_B)==-ENOTRECOVERABLE && pins_get==0);
    p.route.uncertain=false;pin_error=-ENODEV;
    assert(dmux_phn16_provider_reauthorize(&p,&fresh,frames,DMUX_B)==-ENODEV && p.owner==&old);
    pin_error=0;query_error=-EAGAIN;
    assert(dmux_phn16_provider_reauthorize(&p,&fresh,frames,DMUX_B)==-EAGAIN && p.owner==&old && pins_put==1);
    query_error=0;observed=false;
    assert(dmux_phn16_provider_reauthorize(&p,&fresh,frames,DMUX_B)==-ESTALE && p.owner==&old);
    observed=true;p.route.intel_aux_held=false;
    assert(dmux_phn16_provider_reauthorize(&p,&fresh,frames,DMUX_B)==-ESTALE && p.owner==&old);
    p.route.intel_aux_held=true;
    assert(dmux_phn16_provider_reauthorize(&p,&fresh,frames,DMUX_B)==0);
    assert(p.owner==&fresh && old.refs==0 && fresh.refs==2 && owner_get==1 && owner_put==1 && p.route.intel_aux_held);
    p.owner=&old;old.refs=1;observed=false;p.route.intel_aux_held=false;
    assert(dmux_phn16_provider_reauthorize(&p,&fresh,frames,DMUX_A)==0);
    assert(!p.route.intel_aux_held && pins_put==pins_get-1);
    return 0;
}
'''
        compile_run(prefix,function,checks)

    def test_authenticated_request_cannot_refresh_busy_or_held_transactions(self):
        text = (CORE/'dmux_manual.c').read_text()
        function = text[text.index('static int reauthorize_native('):text.index('static long manual_ioctl(')]
        prefix = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include <errno.h>
#define DMUX_MANUAL_ABI 1
#define DMUX_MANUAL_INTEL 1
#define DMUX_MANUAL_NVIDIA 2
#define DMUX_A 1
#define DMUX_B 2
#define DMUX_HELD 4
#define IS_ERR(p) ((intptr_t)(p)<0)
#define PTR_ERR(p) ((int)(intptr_t)(p))
struct lock { bool held; };
static struct lock binding_lock,manual_lock;
static void mutex_lock(struct lock *p) { assert(!p->held);p->held=true; }
static void mutex_unlock(struct lock *p) { assert(p->held);p->held=false; }
struct dmux_manual_request { unsigned abi; int drm_fd[2]; unsigned target; unsigned long generation; struct { unsigned crtc_id,framebuffer_id,mode; } scanout[2]; unsigned long reserved[4]; };
struct dmux_snapshot { bool done,pins_held; unsigned state,route; unsigned long generation; };
struct dmux_drm_owner { int unused; };
struct drm_file { int unused; };
struct file { struct drm_file *private_data; };
struct drm_device { int unused; };
struct drm_framebuffer { int unused; };
struct drm_display_mode { int unused; };
struct dmux_phn16_scanout { void *crtc;struct drm_framebuffer *fb;struct drm_display_mode *mode; };
struct dmux_phn16_provider { int unused; };
static struct dmux_phn16_provider provider;
static struct dmux_phn16_provider *manual_provider=&provider;
static struct dmux_snapshot snapshot={true,false,1,2,1};
static void *manual_tx=(void*)1;
static bool manual_withdrawing;
static struct drm_device dev[2],*manual_devices[2]={&dev[0],&dev[1]};
static struct drm_file priv[2];static struct file files[2]={{&priv[0]},{&priv[1]}},*manual_files[2]={&files[0],&files[1]};
static struct dmux_drm_owner owner;
static struct drm_framebuffer buffers[2];
static int auth_error,owner_error,refresh_error,owners_created,owners_put,refreshes,srcu,frame_put;
static int authenticate(const int fds[2]) { assert(manual_lock.held && binding_lock.held);return manual_withdrawing?-ENODEV:auth_error; }
static bool memchr_inv(const void *data,int value,size_t n) { const unsigned char *p=data;for(size_t i=0;i<n;i++)if(p[i]!=value)return true;return false; }
static void dmux_snapshot(void *tx,struct dmux_snapshot *out) { *out=snapshot; }
static struct dmux_drm_owner *dmux_drm_owner_create(struct drm_device *a,struct file *fa,struct drm_device *b,struct file *fb) {
    assert(manual_withdrawing && !manual_lock.held && binding_lock.held);
    owners_created++;return owner_error?(void*)(intptr_t)owner_error:&owner;
}
static bool drm_dev_enter(struct drm_device *d,int *idx) { *idx=0;srcu++;return true; }
static void drm_dev_exit(int idx) { srcu--; }
static void *drm_crtc_find(struct drm_device *d,struct drm_file *f,unsigned id) { assert(srcu==2);return (void*)1; }
static struct drm_framebuffer *drm_framebuffer_lookup(struct drm_device *d,struct drm_file *f,unsigned id) { return &buffers[d==&dev[0]?0:1]; }
static int drm_handoff_mode_from_user(struct drm_device *d,struct drm_display_mode *mode,const unsigned *input) { return 0; }
static int dmux_phn16_provider_reauthorize(struct dmux_phn16_provider *p,struct dmux_drm_owner *o,struct dmux_phn16_scanout s[2],int target) {
    assert(manual_withdrawing && srcu==0 && target==2 && !manual_lock.held);refreshes++;return refresh_error;
}
static void drm_framebuffer_put(struct drm_framebuffer *f) { frame_put++; }
static void dmux_drm_owner_put(struct dmux_drm_owner *o) { owners_put++; }
'''
        checks = r'''
int main(void) {
    struct dmux_manual_request request={.abi=1,.target=2,.generation=1};
    auth_error=-EACCES;assert(reauthorize_native(&request)==-EACCES && !owners_created);
    auth_error=0;snapshot.done=false;assert(reauthorize_native(&request)==-EBUSY && !owners_created);
    snapshot.done=true;snapshot.pins_held=true;assert(reauthorize_native(&request)==-EBUSY && !owners_created);
    snapshot.pins_held=false;snapshot.state=4;assert(reauthorize_native(&request)==-EBUSY && !owners_created);
    snapshot.state=1;snapshot.generation=2;assert(reauthorize_native(&request)==-ESTALE && !owners_created);
    snapshot.generation=1;snapshot.route=1;assert(reauthorize_native(&request)==-ESTALE && !owners_created);
    snapshot.route=2;owner_error=-ENODEV;assert(reauthorize_native(&request)==-ENODEV && !manual_withdrawing && !owners_put);
    owner_error=0;refresh_error=-ESTALE;assert(reauthorize_native(&request)==-ESTALE);
    assert(!manual_withdrawing && !srcu && owners_put==1 && frame_put==2);
    refresh_error=0;assert(reauthorize_native(&request)==0);
    assert(!manual_withdrawing && !manual_lock.held && !binding_lock.held && !srcu);
    assert(refreshes==2 && owners_put==2 && frame_put==4);
    request.reserved[0]=1;assert(reauthorize_native(&request)==-EINVAL);
    return 0;
}
'''
        compile_run(prefix,function,checks)


if __name__ == '__main__':
    unittest.main()
