// SPDX-License-Identifier: GPL-2.0-only
#include <kunit/test.h>
#include <linux/file.h>
#include <linux/fs.h>
#include <linux/kthread.h>
#include <linux/completion.h>
#include <linux/pm_runtime.h>
#include <drm/display/drm_dp_helper.h>
#include <drm/drm_atomic.h>
#include <drm/drm_atomic_helper.h>
#include <drm/drm_atomic_uapi.h>
#include <drm/drm_connector.h>
#include <drm/drm_managed.h>
#include <drm/drm_plane.h>
#include <drm/drm_crtc.h>
#include <drm/drm_framebuffer.h>
#include <drm/drm_fourcc.h>
#include <drm/drm_auth.h>
#include <drm/drm_device.h>
#include <drm/drm_drv.h>
#include <drm/drm_file.h>
#include <drm/drm_kunit_helpers.h>
#include <drm/drm_display_handoff.h>
#include <drm/drm_vblank.h>
#include "../../drivers/gpu/drm/drm_internal.h"
#include "dmux_drm.h"
#include "dmux_core.h"
#define drm_i915_private mock_dev
#include "i915_handoff.h"

typedef void *intel_wakeref_t;
struct intel_runtime_pm {
	struct device *kdev;
	atomic_t tracked;
	bool fail_get;
};

struct fixture;
struct test_framebuffer {
	struct drm_framebuffer fb;
	struct fixture *fixture;
};
struct nv_drm_handoff_pin;
struct NvKmsKapiDevice { atomic_t refs, retiring; struct fixture *fixture; int index; };
typedef bool NvBool;
#define NV_TRUE true
#define NV_FALSE false
struct nv_drm_device {
	struct drm_device *dev;
	struct mutex lock;
	struct NvKmsKapiDevice *pDevice;
	struct drm_handoff_endpoint *handoff_endpoint;
	u64 handoff_generation;
	unsigned int handoff_borrowers;
	bool handoff_blocked;
	bool handoff_resume_failed;
	struct nv_drm_device *next;
};
static DEFINE_MUTEX(dev_list_mutex);
static struct nv_drm_device *dev_list;
static u32 nv_drm_suspend_count;
#define NV_DRM_LOG_ERR(...) pr_err(__VA_ARGS__)
struct mock_dev {
	struct drm_device drm;
	struct fixture *fixture;
	struct nv_drm_device nv;
	struct NvKmsKapiDevice kapi;
	struct i915_handoff_gate handoff;
	struct intel_runtime_pm runtime_pm;
};
struct fixture {
	struct drm_device *dev[2];
	struct file *file[2];
	struct dmux_drm_owner *owner;
	struct device *parent;
	struct kunit *test;
	struct drm_framebuffer *fb[2];
	struct nv_drm_handoff_pin *pin;
	struct dmux_drm_pins *pair;
	struct i915_handoff_pin *intel_pin;
	struct drm_device *intel_pm_dev;
	int pm_calls, pm_error;
	int pair_gets, pair_puts, fail_get, revoke_get, unplug_get;
	int release_order[2];
	bool no_revoke_hook;
	bool revoke_on_pm, unplug_on_pm;
	bool retire_on_pm, suspend_cycle_on_pm, mixed_pair;
	bool nvidia_suspend_cycle_on_pm;
	bool revoke_at_commit, omit_commit_ref;
	unsigned int submitted_disables, link_requests;
	int link_status;
	unsigned int route_reads, change_route_on_read;
	unsigned int route_read_busy;
	bool change_route_at_publication;
	bool accept_switch, expect_integrated;
	unsigned int switch_admission_busy, switch_submissions;
	unsigned int phase_calls;
	unsigned int phase_admission_busy;
	u32 phase_refusal_status;
	struct drm_framebuffer *live_scanout;
	bool check_intel_fb_destroy;
	int intel_fb_destroyed;
	int withdraw_on_pm_call, withdraw_index;
};
/* mock_drm_getfile retains a drm_device but does not perform drm_open's minor
 * acquisition/open_count increment. Match that test helper's exact lifetime.
 */
static int mock_release(struct inode *inode, struct file *file)
{
	struct drm_file *priv = file->private_data;
	struct drm_device *dev = priv->minor->dev;

	drm_file_free(priv);
	drm_dev_put(dev);
	return 0;
}
static const struct file_operations mock_fops = {
	.owner = THIS_MODULE, .release = mock_release,
	.fop_flags = FOP_UNSIGNED_OFFSET,
};
static void mock_master_drop(struct drm_device *dev, struct drm_file *priv)
{
	struct fixture *f = container_of(dev, struct mock_dev, drm)->fixture;

	if (f->owner)
		dmux_drm_owner_revoke(f->owner);
}
static const struct drm_driver mock_driver = {
	.driver_features = DRIVER_MODESET | DRIVER_ATOMIC | DRIVER_RENDER,
	.name = "dmux-owner-test", .desc = "paired DRM authority tests",
	.major = 1, .minor = 0, .fops = &mock_fops,
	.master_drop = mock_master_drop,
};
/* NVKMS is the mocked hardware boundary here; DRM, PM usage accounting and
 * file/framebuffer references use their real kernel implementations. The
 * actual NVKMS reference algorithm is covered by dmux-nvkms-lifetime.
 */
static bool fake_retain(struct NvKmsKapiDevice *d)
{
	if (atomic_read(&d->retiring))
		return false;
	atomic_inc(&d->refs);
	return true;
}
static void fake_release(struct NvKmsKapiDevice *d)
{
	struct fixture *f = d->fixture;
	struct mock_dev *peer = container_of(f->dev[1 - d->index], struct mock_dev, drm);
	KUNIT_EXPECT_EQ(f->test, drm_framebuffer_read_refcount(f->fb[d->index]),
		1 + (f->live_scanout == f->fb[d->index]));
	KUNIT_EXPECT_EQ(f->test, atomic_read(&f->parent->power.usage_count),
		       atomic_read(&peer->kapi.refs) + 2 * atomic_read(&peer->runtime_pm.tracked));
	KUNIT_EXPECT_EQ(f->test, file_count(f->file[d->index]), 2L);
	atomic_dec(&d->refs);
}
static bool fake_retiring(struct NvKmsKapiDevice *d) { return atomic_read(&d->retiring); }
static const struct {
	bool (*retainDevice)(struct NvKmsKapiDevice *);
	void (*releaseDevice)(struct NvKmsKapiDevice *);
	bool (*deviceIsRetiring)(struct NvKmsKapiDevice *);
} fake_kapi = {fake_retain, fake_release, fake_retiring};
static const typeof(fake_kapi) *const nvKms = &fake_kapi;
static struct mock_dev *to_i915(struct drm_device *dev)
{
	return container_of(dev, struct mock_dev, drm);
}
bool i915_handoff_is_device(struct drm_device *dev)
{
	return dev->driver == &mock_driver;
}
/* Intel tracking is a boundary double. The actual callback bodies, gate,
 * master/file/framebuffer operations and PM usage accounting remain real.
 */
static intel_wakeref_t intel_runtime_pm_get_if_active(struct intel_runtime_pm *rpm)
{
	if (rpm->fail_get || pm_runtime_get_if_active(rpm->kdev) <= 0)
		return NULL;
	atomic_inc(&rpm->tracked);
	return rpm;
}
static void intel_runtime_pm_put(struct intel_runtime_pm *rpm, intel_wakeref_t ref)
{
	struct mock_dev *m = container_of(rpm, struct mock_dev, runtime_pm);

	mutex_lock(&m->handoff.lock);
	KUNIT_EXPECT_GT(m->fixture->test, m->handoff.borrowers, 0U);
	mutex_unlock(&m->handoff.lock);
	atomic_dec(&rpm->tracked);
	pm_runtime_put_autosuspend(rpm->kdev);
}
NvBool nv_drm_handoff_prepare_suspend(void);
static NvBool nv_drm_handoff_resume_endpoints(void);
static int endpoint_resume(struct device *parent)
{
	struct fixture *f = dev_get_drvdata(parent);
	struct drm_device *target = f->intel_pm_dev ?: f->dev[0];
	int ret;
	f->pm_calls++;
	if (f->pm_error)
		return f->pm_error;
	ret = pm_runtime_resume_and_get(parent);
	if (ret >= 0 && f->pm_calls == f->withdraw_on_pm_call) {
		struct mock_dev *m = to_i915(f->dev[f->withdraw_index]);
		struct drm_handoff_endpoint *ep;

		if (f->withdraw_index == 0) {
			ep = m->nv.handoff_endpoint;
			m->nv.handoff_endpoint = NULL;
		} else {
			mutex_lock(&m->handoff.lock);
			ep = m->handoff.endpoint;
			m->handoff.endpoint = NULL;
			mutex_unlock(&m->handoff.lock);
		}
		drm_handoff_endpoint_unregister(ep);
	}
	if (ret >= 0 && f->unplug_on_pm) {
		drm_dev_unplug(target);
		/* A later private-pointer dereference would now be invalid. */
		target->dev_private = ERR_PTR(-ENODEV);
	}
	if (ret >= 0 && f->revoke_on_pm) {
		struct drm_file *p = f->file[target == f->dev[0] ? 0 : 1]->private_data;
		drm_dropmaster_ioctl(target, NULL, p);
		drm_setmaster_ioctl(target, NULL, p);
	}
	if (ret >= 0 && f->nvidia_suspend_cycle_on_pm) {
		KUNIT_EXPECT_TRUE(f->test, nv_drm_handoff_prepare_suspend());
		mutex_lock(&dev_list_mutex);
		KUNIT_EXPECT_TRUE(f->test, nv_drm_handoff_resume_endpoints());
		mutex_unlock(&dev_list_mutex);
	}
	if (ret >= 0 && f->retire_on_pm)
		i915_handoff_retire(to_i915(target));
	if (ret >= 0 && f->suspend_cycle_on_pm) {
		KUNIT_EXPECT_EQ(f->test, i915_handoff_suspend_prepare(to_i915(target)), 0);
		i915_handoff_resume_complete(to_i915(target));
	}
	return ret;
}
#define nv_drm_driver mock_driver
#define pm_runtime_resume_and_get endpoint_resume
#include "nvdrm_endpoint_pin.inc"

#define nv_drm_atomic_state_base_t struct drm_atomic_commit
#include "nvdrm_handoff_scanout.inc"
#include "nvdrm_unreserved_publication.inc"
#undef nv_drm_atomic_state_base_t

/* Run the real NVIDIA endpoint guard. NVKMS apply is a boundary double. */
static int nv_drm_atomic_commit_guarded(struct drm_device *dev,
	struct drm_atomic_commit *state, struct drm_framebuffer *reserved,
	const struct drm_handoff_admission *admission)
{
	struct fixture *f = to_i915(dev)->fixture;
	int ret;

	ret = nv_drm_handoff_check_scanout(state, reserved);
	if (ret)
		return ret;
	if (f->change_route_at_publication) {
		/* Target the real publication admission, independent of earlier
		 * wound/wait retries and their read-only route observations.
		 */
		f->change_route_on_read = f->route_reads + 1;
		f->change_route_at_publication = false;
	}
	ret = admission->enter(admission->data);
	if (ret)
		return ret;
	KUNIT_EXPECT_TRUE(f->test, mutex_is_locked(&to_i915(dev)->nv.lock));
	ret = drm_atomic_helper_swap_state(state, false);
	admission->leave(admission->data);
	if (ret)
		return ret;
	f->submitted_disables++;
	return -ENOTRECOVERABLE;
}

static int nv_drm_submit_pinned_switch(struct nv_drm_handoff_pin *pin,
	struct drm_connector *panel, u32 display, bool discrete, u32 *rm_status)
{
	struct fixture *f = to_i915(pin->dev)->fixture;

	KUNIT_EXPECT_TRUE(f->test, mutex_is_locked(&f->dev[0]->master_mutex));
	KUNIT_EXPECT_TRUE(f->test, mutex_is_locked(&f->dev[1]->master_mutex));
	KUNIT_EXPECT_TRUE(f->test, mutex_is_locked(&pin->nv_dev->lock));
	KUNIT_EXPECT_TRUE(f->test,
		ww_mutex_is_locked(&panel->dev->mode_config.connection_mutex.mutex));
	KUNIT_EXPECT_PTR_EQ(f->test, panel->dev, pin->dev);
	KUNIT_EXPECT_EQ(f->test, display, 0x2000U);
	KUNIT_EXPECT_EQ(f->test, discrete, !f->expect_integrated);
	if (f->switch_admission_busy) {
        f->switch_admission_busy--;
        *rm_status = 0;
        return -EAGAIN;
    }
    f->switch_submissions++;
	*rm_status = 0x1234;
	return f->accept_switch ? 0 : -ENOTRECOVERABLE;
}
static int nv_drm_enable_pinned_link(struct nv_drm_handoff_pin *pin, struct drm_connector *panel)
{
	struct fixture *f = to_i915(pin->dev)->fixture;

	KUNIT_EXPECT_TRUE(f->test, mutex_is_locked(&pin->nv_dev->lock));
	KUNIT_EXPECT_TRUE(f->test, mutex_is_locked(&f->dev[1]->master_mutex));
	KUNIT_EXPECT_TRUE(f->test, ww_mutex_is_locked(&panel->dev->mode_config.connection_mutex.mutex));
	f->link_requests++;
	return f->link_status;
}

static int nv_drm_read_pinned_route(struct nv_drm_handoff_pin *pin,
	struct drm_connector *panel, u32 display, struct drm_handoff_panel_state *out)
{
	struct fixture *f = to_i915(pin->dev)->fixture;

	KUNIT_EXPECT_TRUE(f->test, mutex_is_locked(&pin->nv_dev->lock));
	KUNIT_EXPECT_TRUE(f->test, mutex_is_locked(&f->dev[1]->master_mutex));
	KUNIT_EXPECT_TRUE(f->test,
		ww_mutex_is_locked(&panel->dev->mode_config.connection_mutex.mutex));
	if (f->route_read_busy) {
		f->route_read_busy--;
		return -EAGAIN;
	}
	if (display == 0x4000)
		return -EAGAIN;
	out->acpi_id = 0x8000a450;
	out->discrete = display == 0x2000;
	if (++f->route_reads == f->change_route_on_read)
		out->discrete = !out->discrete;
	return 0;
}
static int nv_drm_run_pinned_phase(struct nv_drm_handoff_pin *pin,
	struct drm_connector *panel, u32 display, bool discrete, bool post, u32 *rm_status)
{
	struct fixture *f = to_i915(pin->dev)->fixture;

	KUNIT_EXPECT_TRUE(f->test, mutex_is_locked(&pin->nv_dev->lock));
	KUNIT_EXPECT_TRUE(f->test, mutex_is_locked(&pin->dev->master_mutex));
	KUNIT_EXPECT_TRUE(f->test,
		ww_mutex_is_locked(&panel->dev->mode_config.connection_mutex.mutex));
	KUNIT_EXPECT_EQ(f->test, display, 0x2000U);
	KUNIT_EXPECT_TRUE(f->test, discrete);
	if (f->phase_admission_busy) {
		f->phase_admission_busy--;
		*rm_status = f->phase_refusal_status;
		return -EAGAIN;
	}
	KUNIT_EXPECT_EQ(f->test, post, f->phase_calls != 0);
	f->phase_calls++;
	*rm_status = 0x12;
	return 0;
}

#include "nvdrm_endpoint_publication.inc"
/* Actual i915 adapter runs against this atomic publication boundary
 * double. The Intel publication body has its own source-body checks.
 */
struct intel_atomic_admission {
	int (*enter)(void *);
	void (*leave)(void *);
	void *data;
};
static int intel_atomic_commit_guarded(struct drm_device *dev,
	struct drm_atomic_commit *state, const struct intel_atomic_admission *admission)
{
	struct fixture *f = to_i915(dev)->fixture;
	int ret;

	if (!f->omit_commit_ref) {
		ret = drm_atomic_helper_setup_commit(state, true);
		if (ret)
			return ret;
	}
	if (f->revoke_at_commit)
		dmux_drm_owner_revoke(f->owner);
	ret = admission->enter(admission->data);
	if (!ret) {
		f->submitted_disables++;
		admission->leave(admission->data);
	}
	return ret;
}

#include "i915_endpoint_pin.inc"
#undef pm_runtime_resume_and_get
#undef nv_drm_driver
#undef drm_i915_private
static void endpoint_put(void *data)
{
	struct fixture *f = data;
	dmux_drm_pins_put(f->pair);
	if (f->intel_pin)
		i915_handoff_pin_put(f->intel_pin);
	if (f->pin)
		nv_drm_handoff_pin_put(f->pin);
	nv_drm_handoff_unpublish(&to_i915(f->dev[0])->nv);
	nv_drm_handoff_unpublish(&to_i915(f->dev[1])->nv);
	i915_handoff_retire(to_i915(f->dev[0]));
	i915_handoff_retire(to_i915(f->dev[1]));
	dev_list = NULL;
}
static void disable_pm(void *data)
{
	struct device *parent = data;
	pm_runtime_put_noidle(parent);
	pm_runtime_disable(parent);
}
static void fb_destroy(struct drm_framebuffer *fb)
{
	struct test_framebuffer *tf = container_of(fb, struct test_framebuffer, fb);
	struct fixture *f = tf->fixture;

	if (f->check_intel_fb_destroy && fb->dev == f->dev[1]) {
		struct mock_dev *m = to_i915(fb->dev);

		mutex_lock(&m->handoff.lock);
		KUNIT_EXPECT_EQ(f->test, m->handoff.borrowers, 1U);
		mutex_unlock(&m->handoff.lock);
		KUNIT_EXPECT_EQ(f->test, atomic_read(&m->runtime_pm.tracked), 1);
		KUNIT_EXPECT_EQ(f->test, atomic_read(&f->parent->power.usage_count), 3);
		f->intel_fb_destroyed++;
	}
	drm_framebuffer_cleanup(fb);
	kfree(tf);
}
static const struct drm_framebuffer_funcs fb_funcs = { .destroy = fb_destroy };
static void put_fb(void *data) { drm_framebuffer_put(data); }
static void close_file(void *p)
{
	fput(p);
	flush_delayed_fput();
}
static void put_owner(void *p)
{
	struct fixture *f = p;
	struct dmux_drm_owner *owner = f->owner;

	f->owner = NULL;
	if (owner)
		dmux_drm_owner_put(owner);
}
static int init(struct kunit *test)
{
	struct fixture *f = kunit_kzalloc(test, sizeof(*f), GFP_KERNEL);
	struct device *parent;
	int i, ret;

	if (!f)
		return -ENOMEM;
	test->priv = f;
	f->test = test;
	parent = drm_kunit_helper_alloc_device(test);
	if (IS_ERR(parent))
		return PTR_ERR(parent);
	f->parent = parent;
	dev_set_drvdata(parent, f);
	pm_runtime_set_active(parent);
	pm_runtime_get_noresume(parent); /* Keep test hardware active; count real refs. */
	pm_runtime_enable(parent);
	ret = kunit_add_action_or_reset(test, disable_pm, parent);
	if (ret)
		return ret;
	for (i = 0; i < 2; i++) {
		struct test_framebuffer *tf;
		struct mock_dev *m = drm_kunit_helper_alloc_drm_device_with_driver(
			test, parent, struct mock_dev, drm, &mock_driver);
		if (IS_ERR(m))
			return PTR_ERR(m);
		m->fixture = f;
		m->runtime_pm.kdev = parent;
		atomic_set(&m->runtime_pm.tracked, 0);
		i915_handoff_init(m);
		m->nv.dev = &m->drm;
		mutex_init(&m->nv.lock);
		m->nv.handoff_generation = 1;
		m->nv.pDevice = &m->kapi;
		m->drm.dev_private = &m->nv;
		atomic_set(&m->kapi.refs, 1);
		m->kapi.fixture = f;
		m->kapi.index = i;
		f->dev[i] = &m->drm;
		tf = kzalloc(sizeof(*tf), GFP_KERNEL);
		if (!tf)
			return -ENOMEM;
		tf->fixture = f;
		f->fb[i] = &tf->fb;
		f->fb[i]->dev = f->dev[i];
		f->fb[i]->format = drm_format_info(DRM_FORMAT_XRGB8888);
		f->fb[i]->width = f->fb[i]->height = 64;
		f->fb[i]->pitches[0] = 256;
		ret = drm_framebuffer_init(f->dev[i], f->fb[i], &fb_funcs);
		if (ret) {
			kfree(f->fb[i]);
			return ret;
		}
		ret = kunit_add_action_or_reset(test, put_fb, f->fb[i]);
		if (ret)
			return ret;
		f->file[i] = mock_drm_getfile(m->drm.primary, O_RDWR);
		if (IS_ERR(f->file[i]))
			return PTR_ERR(f->file[i]);
		ret = kunit_add_action_or_reset(test, close_file, f->file[i]);
		if (ret)
			return ret;
		ret = drm_master_open(f->file[i]->private_data);
		if (ret)
			return ret;
	}
	nv_drm_suspend_count = 0;
	dev_list = &to_i915(f->dev[0])->nv;
	dev_list->next = &to_i915(f->dev[1])->nv;
	f->owner = dmux_drm_owner_create(f->dev[0], f->file[0], f->dev[1], f->file[1]);
	if (IS_ERR(f->owner)) {
		ret = PTR_ERR(f->owner);
		f->owner = NULL;
		return ret;
	}
	ret = kunit_add_action_or_reset(test, put_owner, f);
	if (ret)
		return ret;
	return kunit_add_action_or_reset(test, endpoint_put, f);
}
static void real_files_retained(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct dmux_drm_guard guard = {};

	KUNIT_EXPECT_EQ(test, file_count(f->file[0]), 2L);
	KUNIT_EXPECT_EQ(test, file_count(f->file[1]), 2L);
	KUNIT_ASSERT_EQ(test, dmux_drm_begin(f->owner, &guard), 0);
	put_owner(f); /* guard now owns the last reference */
	KUNIT_EXPECT_EQ(test, file_count(f->file[0]), 2L);
	dmux_drm_end(&guard);
	KUNIT_EXPECT_EQ(test, file_count(f->file[0]), 1L);
	KUNIT_EXPECT_EQ(test, file_count(f->file[1]), 1L);
	dmux_drm_end(&guard); /* idempotent end does not drop again */
}
static void contention_unwinds(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct dmux_drm_guard guard = {};
	int i, ret;

	for (i = 0; i < 2; i++) {
		mutex_lock(&f->dev[i]->master_mutex);
		ret = dmux_drm_begin(f->owner, &guard);
		mutex_unlock(&f->dev[i]->master_mutex);
		KUNIT_EXPECT_EQ(test, ret, -EAGAIN);
		KUNIT_EXPECT_PTR_EQ(test, guard.owner, NULL);
		KUNIT_ASSERT_EQ(test, dmux_drm_begin(f->owner, &guard), 0);
		dmux_drm_end(&guard);
	}
}
static void active_guard_cannot_be_overwritten(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct dmux_drm_guard guard = {};
	KUNIT_ASSERT_EQ(test, dmux_drm_begin(f->owner, &guard), 0);
	KUNIT_EXPECT_EQ(test, dmux_drm_begin(f->owner, &guard), -EBUSY);
	KUNIT_EXPECT_PTR_EQ(test, guard.owner, f->owner);
	dmux_drm_end(&guard);
	KUNIT_ASSERT_EQ(test, dmux_drm_begin(f->owner, &guard), 0);
	dmux_drm_end(&guard);
}
static void master_drop_reacquire_revokes_old_owner(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct dmux_drm_guard guard = {};
	struct drm_file *p = f->file[0]->private_data;

	KUNIT_ASSERT_EQ(test, drm_dropmaster_ioctl(f->dev[0], NULL, p), 0);
	KUNIT_EXPECT_EQ(test, dmux_drm_begin(f->owner, &guard), -EACCES);
	KUNIT_ASSERT_EQ(test, drm_setmaster_ioctl(f->dev[0], NULL, p), 0);
	KUNIT_EXPECT_TRUE(test, drm_is_current_master(p));
	KUNIT_EXPECT_EQ(test, dmux_drm_begin(f->owner, &guard), -EACCES);
}
static void core_epoch_rejects_reacquire_without_driver_hook(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct dmux_drm_guard guard = {};
	struct drm_file *p = f->file[0]->private_data;
	struct dmux_drm_owner *owner = f->owner;
	int dropped, acquired = -EINVAL;

	/* Deliberately remove the test driver's explicit revoke hook target.
	 * The real DRM core generation must invalidate the old owner anyway.
	 */
	f->owner = NULL;
	dropped = drm_dropmaster_ioctl(f->dev[0], NULL, p);
	if (!dropped)
		acquired = drm_setmaster_ioctl(f->dev[0], NULL, p);
	f->owner = owner;
	KUNIT_ASSERT_EQ(test, dropped, 0);
	KUNIT_ASSERT_EQ(test, acquired, 0);
	KUNIT_EXPECT_TRUE(test, drm_is_current_master(p));
	KUNIT_EXPECT_EQ(test, dmux_drm_begin(f->owner, &guard), -EACCES);
}
static void epoch_saturates_and_refuses_new_owners(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct dmux_drm_guard guard = {};
	struct dmux_drm_owner *o;
	struct drm_file *p = f->file[0]->private_data;

	mutex_lock(&f->dev[0]->master_mutex);
	f->dev[0]->master_epoch = U64_MAX;
	mutex_unlock(&f->dev[0]->master_mutex);
	KUNIT_EXPECT_EQ(test, dmux_drm_begin(f->owner, &guard), -EOVERFLOW);
	o = dmux_drm_owner_create(f->dev[0], f->file[0], f->dev[1], f->file[1]);
	KUNIT_EXPECT_EQ(test, PTR_ERR(o), -EOVERFLOW);
	KUNIT_ASSERT_EQ(test, drm_dropmaster_ioctl(f->dev[0], NULL, p), 0);
	mutex_lock(&f->dev[0]->master_mutex);
	KUNIT_EXPECT_EQ(test, f->dev[0]->master_epoch, U64_MAX);
	mutex_unlock(&f->dev[0]->master_mutex);
}
struct drop_task {
	struct drm_device *dev;
	struct file *file;
	struct completion entered, done;
	int result;
};
static int drop_thread(void *data)
{
	struct drop_task *d = data;
	complete(&d->entered);
	d->result = drm_dropmaster_ioctl(d->dev, NULL, d->file->private_data);
	fput(d->file);
	complete(&d->done);
	for (;;) {
		set_current_state(TASK_INTERRUPTIBLE);
		if (kthread_should_stop())
			break;
		schedule();
	}
	__set_current_state(TASK_RUNNING);
	return 0;
}
static void master_drop_waits_for_active_guard(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct dmux_drm_guard guard = {};
	struct drop_task d = { .dev = f->dev[0], .file = f->file[0] };
	struct task_struct *thread;
	unsigned long early;
	int admitted;

	init_completion(&d.entered);
	init_completion(&d.done);
	KUNIT_ASSERT_EQ(test, dmux_drm_begin(f->owner, &guard), 0);
	get_file(d.file);
	thread = kthread_run(drop_thread, &d, "dmux-drop-master");
	if (IS_ERR(thread)) {
		fput(d.file);
		dmux_drm_end(&guard);
		KUNIT_FAIL(test, "cannot create master-drop thread");
		return;
	}
	wait_for_completion(&d.entered);
	early = wait_for_completion_timeout(&d.done, 1);
	/* This check is protected by the active authority guard. */
	admitted = f->dev[0]->master ==
		((struct drm_file *)f->file[0]->private_data)->master;
	dmux_drm_end(&guard);
	wait_for_completion(&d.done);
	kthread_stop(thread);
	KUNIT_EXPECT_EQ(test, early, 0UL);
	KUNIT_EXPECT_TRUE(test, admitted);
	KUNIT_EXPECT_EQ(test, d.result, 0);
	KUNIT_EXPECT_EQ(test, dmux_drm_begin(f->owner, &guard), -EACCES);
}
static void split_master_is_rejected(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct file *other = mock_drm_getfile(f->dev[1]->primary, O_RDWR);
	struct dmux_drm_owner *o;

	KUNIT_ASSERT_FALSE(test, IS_ERR(other));
	KUNIT_ASSERT_EQ(test, kunit_add_action_or_reset(test, close_file, other), 0);
	KUNIT_ASSERT_EQ(test, drm_master_open(other->private_data), 0);
	KUNIT_EXPECT_FALSE(test, drm_is_current_master(other->private_data));
	o = dmux_drm_owner_create(f->dev[0], f->file[0], f->dev[1], other);
	KUNIT_EXPECT_EQ(test, PTR_ERR(o), -EACCES);
	KUNIT_EXPECT_EQ(test, file_count(other), 1L);
}
static void render_and_wrong_device_rejected(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct file *render = mock_drm_getfile(f->dev[1]->render, O_RDWR);
	struct dmux_drm_owner *o;

	KUNIT_ASSERT_FALSE(test, IS_ERR(render));
	KUNIT_ASSERT_EQ(test, kunit_add_action_or_reset(test, close_file, render), 0);
	o = dmux_drm_owner_create(f->dev[0], f->file[0], f->dev[1], render);
	KUNIT_EXPECT_EQ(test, PTR_ERR(o), -EINVAL);
	KUNIT_EXPECT_EQ(test, file_count(render), 1L);
	o = dmux_drm_owner_create(f->dev[0], f->file[1], f->dev[1], f->file[0]);
	KUNIT_EXPECT_EQ(test, PTR_ERR(o), -EINVAL);
}
static void lessee_master_is_not_panel_authority(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct drm_device *dev = f->dev[1];
	struct file *file = mock_drm_getfile(dev->primary, O_RDWR);
	struct drm_file *p;
	struct drm_master *lessee, *lessor;
	struct dmux_drm_owner *o;
	int id;

	KUNIT_ASSERT_FALSE(test, IS_ERR(file));
	KUNIT_ASSERT_EQ(test, kunit_add_action_or_reset(test, close_file, file), 0);
	p = file->private_data;
	lessee = drm_master_create(dev);
	KUNIT_ASSERT_NOT_NULL(test, lessee);
	lessor = drm_file_get_master(f->file[1]->private_data);
	/* Construct a real empty DRM lease tree, matching the core's lease
	 * object layout. No lease ioctl, userspace memory or hardware is used.
	 */
	mutex_lock(&dev->mode_config.idr_mutex);
	id = idr_alloc(&lessor->lessee_idr, lessee, 1, 0, GFP_KERNEL);
	if (id >= 0) {
		lessee->lessee_id = id;
		lessee->lessor = lessor;
		list_add_tail(&lessee->lessee_list, &lessor->lessees);
	}
	mutex_unlock(&dev->mode_config.idr_mutex);
	if (id < 0) {
		drm_master_put(&lessee);
		drm_master_put(&lessor);
		KUNIT_FAIL(test, "lease fixture allocation failed");
		return;
	}
	mutex_lock(&dev->master_mutex);
	spin_lock(&p->master_lookup_lock);
	p->master = lessee;
	p->is_master = true;
	spin_unlock(&p->master_lookup_lock);
	mutex_unlock(&dev->master_mutex);
	KUNIT_EXPECT_TRUE(test, drm_is_current_master(p));
	o = dmux_drm_owner_create(f->dev[0], f->file[0], dev, file);
	KUNIT_EXPECT_EQ(test, PTR_ERR(o), -EACCES);
	KUNIT_EXPECT_EQ(test, file_count(file), 1L);
}
static void unplug_prevents_admission(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct dmux_drm_guard guard = {};

	drm_dev_unplug(f->dev[1]);
	KUNIT_EXPECT_EQ(test, dmux_drm_begin(f->owner, &guard), -ENODEV);
	KUNIT_EXPECT_PTR_EQ(test, guard.owner, NULL);
}
static u64 endpoint_epoch(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct dmux_drm_guard guard = {};
	u64 epoch = U64_MAX;
	int ret = dmux_drm_begin(f->owner, &guard);
	KUNIT_EXPECT_EQ(test, ret, 0);
	if (ret)
		return epoch;
	KUNIT_EXPECT_EQ(test, dmux_drm_guard_epoch(&guard, f->dev[0], &epoch), 0);
	dmux_drm_end(&guard);
	return epoch;
}
static void endpoint_resources_balance(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct mock_dev *m = container_of(f->dev[0], struct mock_dev, drm);
	u64 epoch = endpoint_epoch(test);
	KUNIT_ASSERT_EQ(test, nv_drm_handoff_pin_get(f->dev[0], f->file[0], epoch,
				f->fb[0], &f->pin), 0);
	KUNIT_EXPECT_EQ(test, file_count(f->file[0]), 3L);
	KUNIT_EXPECT_EQ(test, drm_framebuffer_read_refcount(f->fb[0]), 2);
	KUNIT_EXPECT_EQ(test, atomic_read(&f->parent->power.usage_count), 2);
	KUNIT_EXPECT_EQ(test, atomic_read(&m->kapi.refs), 2);
	KUNIT_EXPECT_FALSE(test, nv_drm_handoff_pin_retiring(f->pin));
	atomic_set(&m->kapi.retiring, 1);
	KUNIT_EXPECT_TRUE(test, nv_drm_handoff_pin_retiring(f->pin));
	nv_drm_handoff_pin_put(f->pin);
	f->pin = NULL;
	KUNIT_EXPECT_EQ(test, atomic_read(&m->kapi.refs), 1);
}
static void endpoint_stale_epoch_before_pm(struct kunit *test)
{
	struct fixture *f = test->priv;
	u64 epoch = endpoint_epoch(test);
	KUNIT_EXPECT_EQ(test, nv_drm_handoff_pin_get(f->dev[0], f->file[0], epoch+1,
				f->fb[0], &f->pin), -ESTALE);
	KUNIT_EXPECT_EQ(test, f->pm_calls, 0);
	KUNIT_EXPECT_PTR_EQ(test, f->pin, NULL);
	KUNIT_EXPECT_EQ(test, file_count(f->file[0]), 2L);
}
static void endpoint_revoked_during_pm(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct mock_dev *m = container_of(f->dev[0], struct mock_dev, drm);
	u64 epoch = endpoint_epoch(test);
	f->revoke_on_pm = true;
	KUNIT_EXPECT_EQ(test, nv_drm_handoff_pin_get(f->dev[0], f->file[0], epoch,
				f->fb[0], &f->pin), -ESTALE);
	KUNIT_EXPECT_EQ(test, f->pm_calls, 1);
	KUNIT_EXPECT_EQ(test, atomic_read(&f->parent->power.usage_count), 1);
	KUNIT_EXPECT_EQ(test, atomic_read(&m->kapi.refs), 1);
	KUNIT_EXPECT_EQ(test, drm_framebuffer_read_refcount(f->fb[0]), 1);
	KUNIT_EXPECT_EQ(test, file_count(f->file[0]), 2L);
}
static void endpoint_pm_failure_unwinds(struct kunit *test)
{
	struct fixture *f = test->priv;
	u64 epoch = endpoint_epoch(test);
	f->pm_error = -EIO;
	KUNIT_EXPECT_EQ(test, nv_drm_handoff_pin_get(f->dev[0], f->file[0], epoch,
				f->fb[0], &f->pin), -EIO);
	KUNIT_EXPECT_EQ(test, atomic_read(&f->parent->power.usage_count), 1);
	KUNIT_EXPECT_EQ(test, file_count(f->file[0]), 2L);
}
static void endpoint_retiring_and_contention_unwind(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct mock_dev *m = container_of(f->dev[0], struct mock_dev, drm);
	u64 epoch = endpoint_epoch(test);
	int ret;
	mutex_lock(&f->dev[0]->master_mutex);
	ret = nv_drm_handoff_pin_get(f->dev[0], f->file[0], epoch, f->fb[0], &f->pin);
	mutex_unlock(&f->dev[0]->master_mutex);
	KUNIT_EXPECT_EQ(test, ret, -EAGAIN);
	KUNIT_EXPECT_EQ(test, f->pm_calls, 0);
	mutex_lock(&m->nv.lock);
	ret = nv_drm_handoff_pin_get(f->dev[0], f->file[0], epoch, f->fb[0], &f->pin);
	mutex_unlock(&m->nv.lock);
	KUNIT_EXPECT_EQ(test, ret, -EAGAIN);
	atomic_set(&m->kapi.retiring, 1);
	KUNIT_EXPECT_EQ(test, nv_drm_handoff_pin_get(f->dev[0], f->file[0], epoch,
				f->fb[0], &f->pin), -ESHUTDOWN);
	KUNIT_EXPECT_EQ(test, atomic_read(&f->parent->power.usage_count), 1);
	KUNIT_EXPECT_EQ(test, file_count(f->file[0]), 2L);
	KUNIT_EXPECT_EQ(test, atomic_read(&m->kapi.refs), 1);
}
static void endpoint_missing_private_and_unplug_during_pm(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct mock_dev *m = container_of(f->dev[0], struct mock_dev, drm);
	u64 epoch = endpoint_epoch(test);
	m->nv.pDevice = NULL;
	KUNIT_EXPECT_EQ(test, nv_drm_handoff_pin_get(f->dev[0], f->file[0], epoch,
				f->fb[0], &f->pin), -ESHUTDOWN);
	m->nv.pDevice = &m->kapi;
	f->unplug_on_pm = true;
	KUNIT_EXPECT_EQ(test, nv_drm_handoff_pin_get(f->dev[0], f->file[0], epoch,
				f->fb[0], &f->pin), -ENODEV);
	KUNIT_EXPECT_EQ(test, atomic_read(&m->kapi.refs), 1);
	KUNIT_EXPECT_EQ(test, atomic_read(&f->parent->power.usage_count), 1);
	KUNIT_EXPECT_EQ(test, file_count(f->file[0]), 2L);
	KUNIT_EXPECT_EQ(test, drm_framebuffer_read_refcount(f->fb[0]), 1);
}
static void endpoint_wrong_fb_and_unplug_rejected(struct kunit *test)
{
	struct fixture *f = test->priv;
	u64 epoch = endpoint_epoch(test);
	KUNIT_EXPECT_EQ(test, nv_drm_handoff_pin_get(f->dev[0], f->file[0], epoch,
				f->fb[1], &f->pin), -EINVAL);
	KUNIT_EXPECT_EQ(test, f->pm_calls, 0);
	drm_dev_unplug(f->dev[0]);
	KUNIT_EXPECT_EQ(test, nv_drm_handoff_pin_get(f->dev[0], f->file[0], epoch,
				f->fb[0], &f->pin), -ENODEV);
	KUNIT_EXPECT_EQ(test, f->pm_calls, 0);
}
static int pair_get(void *data, struct drm_device *dev, struct file *file,
		    u64 epoch, struct drm_framebuffer *fb, void **out)
{
	struct fixture *f = data;
	struct nv_drm_handoff_pin *pin = NULL;
	int ret;

	*out = NULL;
	/* Both ownership mutexes must be released before driver/PM work. */
	lockdep_assert_not_held(&f->dev[0]->master_mutex);
	lockdep_assert_not_held(&f->dev[1]->master_mutex);
	f->pair_gets++;
	if (f->pair_gets == f->fail_get)
		return -EIO;
	if (f->mixed_pair && dev == f->dev[1]) {
		ret = i915_handoff_pin_get(dev, file, epoch, fb, &f->intel_pin);
		if (!ret)
			*out = f->intel_pin;
		return ret;
	}
	ret = nv_drm_handoff_pin_get(dev, file, epoch, fb, &pin);
	if (ret)
		return ret;
	*out = pin;
	if (f->pair_gets == f->revoke_get) {
		struct dmux_drm_owner *owner = f->owner;

		/* Drop the first acquired endpoint while acquiring its peer. */
		if (f->no_revoke_hook)
			f->owner = NULL;
		drm_dropmaster_ioctl(f->dev[0], NULL, f->file[0]->private_data);
		drm_setmaster_ioctl(f->dev[0], NULL, f->file[0]->private_data);
		f->owner = owner;
	}
	if (f->pair_gets == f->unplug_get)
		drm_dev_unplug(f->dev[0]);
	return 0;
}
static void pair_put(void *data, void *pin)
{
	struct fixture *f = data;
	struct nv_drm_handoff_pin *p = pin;

	lockdep_assert_not_held(&f->dev[0]->master_mutex);
	lockdep_assert_not_held(&f->dev[1]->master_mutex);
	if (f->mixed_pair && pin == f->intel_pin) {
		f->release_order[f->pair_puts++] = 1;
		i915_handoff_pin_put(f->intel_pin);
		f->intel_pin = NULL;
		return;
	}
	f->release_order[f->pair_puts++] = p->dev == f->dev[0] ? 0 : 1;
	nv_drm_handoff_pin_put(p);
}
static int acquire_pair(struct fixture *f, bool reverse)
{
	struct dmux_drm_endpoint endpoints[2];
	int i;

	for (i = 0; i < 2; i++) {
		int index = reverse ? 1 - i : i;
		endpoints[i] = (struct dmux_drm_endpoint) {
			.dev = f->dev[index], .fb = f->fb[index], .data = f,
			.ops = { .owner = THIS_MODULE, .get = pair_get, .put = pair_put },
		};
	}
	return dmux_drm_pins_get(f->owner, endpoints, &f->pair);
}
static void pair_balanced_reverse_cleanup(struct kunit *test)
{
	struct fixture *f = test->priv;
	int i;

	KUNIT_ASSERT_EQ(test, acquire_pair(f, false), 0);
	for (i = 0; i < 2; i++) {
		KUNIT_EXPECT_EQ(test, file_count(f->file[i]), 3L);
		KUNIT_EXPECT_EQ(test, drm_framebuffer_read_refcount(f->fb[i]), 2);
	}
	KUNIT_EXPECT_EQ(test, atomic_read(&f->parent->power.usage_count), 3);
	dmux_drm_pins_put(f->pair);
	f->pair = NULL;
	KUNIT_EXPECT_EQ(test, f->pair_puts, 2);
	KUNIT_EXPECT_EQ(test, f->release_order[0], 1);
	KUNIT_EXPECT_EQ(test, f->release_order[1], 0);
	KUNIT_EXPECT_EQ(test, atomic_read(&f->parent->power.usage_count), 1);
}
static void pair_reverse_endpoint_order(struct kunit *test)
{
	struct fixture *f = test->priv;

	KUNIT_ASSERT_EQ(test, acquire_pair(f, true), 0);
	dmux_drm_pins_put(f->pair);
	f->pair = NULL;
	KUNIT_EXPECT_EQ(test, f->release_order[0], 0);
	KUNIT_EXPECT_EQ(test, f->release_order[1], 1);
}
static void pair_second_failure_unwinds_first(struct kunit *test)
{
	struct fixture *f = test->priv;

	f->fail_get = 2;
	KUNIT_EXPECT_EQ(test, acquire_pair(f, false), -EIO);
	KUNIT_EXPECT_PTR_EQ(test, f->pair, NULL);
	KUNIT_EXPECT_EQ(test, f->pair_puts, 1);
	KUNIT_EXPECT_EQ(test, f->release_order[0], 0);
	KUNIT_EXPECT_EQ(test, file_count(f->file[0]), 2L);
	KUNIT_EXPECT_EQ(test, atomic_read(&f->parent->power.usage_count), 1);
}
static void pair_revalidates_peer_after_acquisition(struct kunit *test)
{
	struct fixture *f = test->priv;

	f->revoke_get = 2;
	KUNIT_EXPECT_EQ(test, acquire_pair(f, false), -EACCES);
	KUNIT_EXPECT_PTR_EQ(test, f->pair, NULL);
	KUNIT_EXPECT_EQ(test, f->pair_puts, 2);
	KUNIT_EXPECT_EQ(test, atomic_read(&f->parent->power.usage_count), 1);
}
static void pair_unplug_after_acquisition_unwinds(struct kunit *test)
{
	struct fixture *f = test->priv;

	f->unplug_get = 2;
	KUNIT_EXPECT_EQ(test, acquire_pair(f, false), -ENODEV);
	KUNIT_EXPECT_PTR_EQ(test, f->pair, NULL);
	KUNIT_EXPECT_EQ(test, f->pair_puts, 2);
}
static void pair_rejects_revoked_owner_before_callbacks(struct kunit *test)
{
	struct fixture *f = test->priv;

	dmux_drm_owner_revoke(f->owner);
	KUNIT_EXPECT_EQ(test, acquire_pair(f, false), -EACCES);
	KUNIT_EXPECT_EQ(test, f->pair_gets, 0);
}
static void pair_epoch_revalidation_without_revoke_hook(struct kunit *test)
{
	struct fixture *f = test->priv;

	f->no_revoke_hook = true;
	f->revoke_get = 2;
	KUNIT_EXPECT_EQ(test, acquire_pair(f, false), -EACCES);
	KUNIT_EXPECT_PTR_EQ(test, f->pair, NULL);
	KUNIT_EXPECT_EQ(test, f->pair_puts, 2);
}
static void pair_keeps_owner_until_final_cleanup(struct kunit *test)
{
	struct fixture *f = test->priv;

	KUNIT_ASSERT_EQ(test, acquire_pair(f, false), 0);
	put_owner(f);
	KUNIT_EXPECT_EQ(test, file_count(f->file[0]), 3L);
	dmux_drm_pins_put(f->pair);
	f->pair = NULL;
	KUNIT_EXPECT_EQ(test, file_count(f->file[0]), 1L);
	KUNIT_EXPECT_EQ(test, file_count(f->file[1]), 1L);
}
static void pair_first_failure_has_no_cleanup_callback(struct kunit *test)
{
	struct fixture *f = test->priv;

	f->fail_get = 1;
	KUNIT_EXPECT_EQ(test, acquire_pair(f, false), -EIO);
	KUNIT_EXPECT_EQ(test, f->pair_gets, 1);
	KUNIT_EXPECT_EQ(test, f->pair_puts, 0);
	KUNIT_EXPECT_PTR_EQ(test, f->pair, NULL);
}
static u64 intel_epoch(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct dmux_drm_guard guard = {};
	u64 epoch = U64_MAX;
	int ret = dmux_drm_begin(f->owner, &guard);

	KUNIT_EXPECT_EQ(test, ret, 0);
	if (!ret) {
		KUNIT_EXPECT_EQ(test, dmux_drm_guard_epoch(&guard, f->dev[1], &epoch), 0);
		dmux_drm_end(&guard);
	}
	return epoch;
}
static int acquire_intel(struct kunit *test)
{
	struct fixture *f = test->priv;
	u64 epoch = intel_epoch(test);

	f->intel_pm_dev = f->dev[1];
	return i915_handoff_pin_get(f->dev[1], f->file[1], epoch,
				    f->fb[1], &f->intel_pin);
}
static void intel_resources_balance(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct mock_dev *m = to_i915(f->dev[1]);

	KUNIT_ASSERT_EQ(test, acquire_intel(test), 0);
	KUNIT_EXPECT_EQ(test, m->handoff.borrowers, 1U);
	KUNIT_EXPECT_EQ(test, atomic_read(&m->runtime_pm.tracked), 1);
	KUNIT_EXPECT_EQ(test, atomic_read(&f->parent->power.usage_count), 3);
	KUNIT_EXPECT_EQ(test, file_count(f->file[1]), 3L);
	KUNIT_EXPECT_EQ(test, drm_framebuffer_read_refcount(f->fb[1]), 2);
	i915_handoff_pin_put(f->intel_pin);
	f->intel_pin = NULL;
	KUNIT_EXPECT_EQ(test, m->handoff.borrowers, 0U);
	KUNIT_EXPECT_EQ(test, atomic_read(&m->runtime_pm.tracked), 0);
	KUNIT_EXPECT_EQ(test, atomic_read(&f->parent->power.usage_count), 1);
	KUNIT_EXPECT_EQ(test, file_count(f->file[1]), 2L);
	KUNIT_EXPECT_EQ(test, drm_framebuffer_read_refcount(f->fb[1]), 1);
}
static void intel_resume_failure_unwinds(struct kunit *test)
{
	struct fixture *f = test->priv;

	f->pm_error = -EIO;
	KUNIT_EXPECT_EQ(test, acquire_intel(test), -EIO);
	KUNIT_EXPECT_PTR_EQ(test, f->intel_pin, NULL);
	KUNIT_EXPECT_EQ(test, atomic_read(&f->parent->power.usage_count), 1);
	KUNIT_EXPECT_EQ(test, file_count(f->file[1]), 2L);
}
static void intel_tracked_wakeref_failure_unwinds(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct mock_dev *m = to_i915(f->dev[1]);

	m->runtime_pm.fail_get = true;
	KUNIT_EXPECT_EQ(test, acquire_intel(test), -EAGAIN);
	KUNIT_EXPECT_EQ(test, m->handoff.borrowers, 0U);
	KUNIT_EXPECT_EQ(test, atomic_read(&m->runtime_pm.tracked), 0);
	KUNIT_EXPECT_EQ(test, atomic_read(&f->parent->power.usage_count), 1);
}
static void intel_retirement_during_resume_rejected(struct kunit *test)
{
	struct fixture *f = test->priv;

	f->retire_on_pm = true;
	KUNIT_EXPECT_EQ(test, acquire_intel(test), -ESHUTDOWN);
	KUNIT_EXPECT_EQ(test, atomic_read(&f->parent->power.usage_count), 1);
	KUNIT_EXPECT_PTR_EQ(test, f->intel_pin, NULL);
}
static void intel_suspend_cycle_during_resume_is_stale(struct kunit *test)
{
	struct fixture *f = test->priv;

	f->suspend_cycle_on_pm = true;
	KUNIT_EXPECT_EQ(test, acquire_intel(test), -ESTALE);
	KUNIT_EXPECT_EQ(test, atomic_read(&f->parent->power.usage_count), 1);
}
static void intel_master_change_during_resume_is_stale(struct kunit *test)
{
	struct fixture *f = test->priv;

	f->revoke_on_pm = true;
	KUNIT_EXPECT_EQ(test, acquire_intel(test), -ESTALE);
	KUNIT_EXPECT_EQ(test, atomic_read(&f->parent->power.usage_count), 1);
}
static void intel_suspend_rejects_borrower_and_reopens(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct mock_dev *m = to_i915(f->dev[1]);
	int calls;

	KUNIT_ASSERT_EQ(test, acquire_intel(test), 0);
	KUNIT_EXPECT_EQ(test, i915_handoff_suspend_prepare(m), -EBUSY);
	i915_handoff_pin_put(f->intel_pin);
	f->intel_pin = NULL;
	KUNIT_ASSERT_EQ(test, i915_handoff_suspend_prepare(m), 0);
	calls = f->pm_calls;
	KUNIT_EXPECT_EQ(test, acquire_intel(test), -EBUSY);
	KUNIT_EXPECT_EQ(test, f->pm_calls, calls);
	i915_handoff_resume_complete(m);
	KUNIT_ASSERT_EQ(test, acquire_intel(test), 0);
}
struct intel_retire_task {
	struct mock_dev *dev;
	struct completion started, finished;
};
static int intel_retire_thread(void *data)
{
	struct intel_retire_task *task = data;

	complete(&task->started);
	i915_handoff_retire(task->dev);
	complete(&task->finished);
	while (!kthread_should_stop()) {
		set_current_state(TASK_INTERRUPTIBLE);
		if (!kthread_should_stop())
			schedule();
	}
	__set_current_state(TASK_RUNNING);
	return 0;
}
static void intel_retire_waits_for_resource_cleanup(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct mock_dev *m = to_i915(f->dev[1]);
	struct intel_retire_task task = { .dev = m };
	struct task_struct *thread;
	struct i915_handoff_pin *second;
	unsigned long done;

	KUNIT_ASSERT_EQ(test, acquire_intel(test), 0);
	KUNIT_ASSERT_EQ(test, i915_handoff_pin_get(f->dev[1], f->file[1],
		intel_epoch(test), f->fb[1], &second), 0);
	/* Leave only the two reservation references. The final pin must really
	 * destroy the framebuffer before retiring can release driver state.
	 */
	kunit_release_action(test, put_fb, f->fb[1]);
	f->check_intel_fb_destroy = true;
	init_completion(&task.started);
	init_completion(&task.finished);
	thread = kthread_run(intel_retire_thread, &task, "dmux-i915-retire");
	KUNIT_ASSERT_FALSE(test, IS_ERR(thread));
	KUNIT_EXPECT_NE(test, wait_for_completion_timeout(&task.started, HZ), 0UL);
	done = wait_for_completion_timeout(&task.finished, msecs_to_jiffies(20));
	KUNIT_EXPECT_EQ(test, done, 0UL);
	i915_handoff_pin_put(second);
	KUNIT_EXPECT_EQ(test, m->handoff.borrowers, 1U);
	KUNIT_EXPECT_FALSE(test, completion_done(&task.finished));
	i915_handoff_pin_put(f->intel_pin);
	f->intel_pin = NULL;
	f->fb[1] = NULL;
	KUNIT_EXPECT_NE(test, wait_for_completion_timeout(&task.finished, HZ), 0UL);
	kthread_stop(thread);
	KUNIT_EXPECT_EQ(test, m->handoff.borrowers, 0U);
	KUNIT_EXPECT_EQ(test, atomic_read(&m->runtime_pm.tracked), 0);
	KUNIT_EXPECT_EQ(test, atomic_read(&f->parent->power.usage_count), 1);
	KUNIT_EXPECT_EQ(test, f->intel_fb_destroyed, 1);
	i915_handoff_resume_complete(m);
	KUNIT_EXPECT_TRUE(test, m->handoff.retiring);
}
static void mixed_intel_nvidia_pair_balances(struct kunit *test)
{
	struct fixture *f = test->priv;

	f->mixed_pair = true;
	KUNIT_ASSERT_EQ(test, acquire_pair(f, false), 0);
	KUNIT_EXPECT_EQ(test, atomic_read(&f->parent->power.usage_count), 4);
	dmux_drm_pins_put(f->pair);
	f->pair = NULL;
	KUNIT_EXPECT_EQ(test, atomic_read(&f->parent->power.usage_count), 1);
	KUNIT_EXPECT_EQ(test, f->pair_puts, 2);
}
static void mixed_pair_intel_failure_unwinds_nvidia(struct kunit *test)
{
	struct fixture *f = test->priv;

	f->mixed_pair = true;
	to_i915(f->dev[1])->runtime_pm.fail_get = true;
	KUNIT_EXPECT_EQ(test, acquire_pair(f, false), -EAGAIN);
	KUNIT_EXPECT_EQ(test, f->pair_puts, 1);
	KUNIT_EXPECT_EQ(test, atomic_read(&f->parent->power.usage_count), 1);
	KUNIT_EXPECT_EQ(test, file_count(f->file[0]), 2L);
}
static void mixed_pair_reverse_order_balances(struct kunit *test)
{
	struct fixture *f = test->priv;

	f->mixed_pair = true;
	KUNIT_ASSERT_EQ(test, acquire_pair(f, true), 0);
	dmux_drm_pins_put(f->pair);
	f->pair = NULL;
	KUNIT_EXPECT_EQ(test, f->release_order[0], 0);
	KUNIT_EXPECT_EQ(test, f->release_order[1], 1);
	KUNIT_EXPECT_EQ(test, atomic_read(&f->parent->power.usage_count), 1);
}
static void intel_counter_exhaustion_does_not_wrap(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct mock_dev *m = to_i915(f->dev[1]);

	mutex_lock(&m->handoff.lock);
	m->handoff.borrowers = UINT_MAX;
	mutex_unlock(&m->handoff.lock);
	KUNIT_EXPECT_EQ(test, acquire_intel(test), -EOVERFLOW);
	KUNIT_EXPECT_EQ(test, m->handoff.borrowers, UINT_MAX);
	mutex_lock(&m->handoff.lock);
	m->handoff.borrowers = 0;
	m->handoff.generation = U64_MAX;
	mutex_unlock(&m->handoff.lock);
	KUNIT_EXPECT_EQ(test, acquire_intel(test), -ESHUTDOWN);
	i915_handoff_resume_complete(m);
	KUNIT_EXPECT_EQ(test, acquire_intel(test), -ESHUTDOWN);
}
static int publish_driver_pair(struct fixture *f)
{
	int ret = nv_drm_handoff_publish(&to_i915(f->dev[0])->nv);

	if (ret)
		return ret;
	ret = i915_handoff_publish(to_i915(f->dev[1]));
	if (ret)
		nv_drm_handoff_unpublish(&to_i915(f->dev[0])->nv);
	return ret;
}
static int acquire_registered_pair(struct fixture *f)
{
	return dmux_drm_registered_pins_get(f->owner,
		f->dev[0], f->fb[0], f->dev[1], f->fb[1], &f->pair);
}
static void registered_pair_balances(struct kunit *test)
{
	struct fixture *f = test->priv;

	KUNIT_ASSERT_EQ(test, publish_driver_pair(f), 0);
	KUNIT_ASSERT_EQ(test, acquire_registered_pair(f), 0);
	KUNIT_EXPECT_EQ(test, atomic_read(&f->parent->power.usage_count), 4);
	KUNIT_EXPECT_EQ(test, file_count(f->file[0]), 3L);
	KUNIT_EXPECT_EQ(test, file_count(f->file[1]), 3L);
	dmux_drm_pins_put(f->pair);
	f->pair = NULL;
	KUNIT_EXPECT_EQ(test, atomic_read(&f->parent->power.usage_count), 1);
	KUNIT_EXPECT_EQ(test, to_i915(f->dev[1])->handoff.borrowers, 0U);
}
static void registered_pair_missing_peer_has_no_pm(struct kunit *test)
{
	struct fixture *f = test->priv;

	KUNIT_ASSERT_EQ(test, nv_drm_handoff_publish(&to_i915(f->dev[0])->nv), 0);
	KUNIT_EXPECT_EQ(test, acquire_registered_pair(f), -ENODEV);
	KUNIT_EXPECT_PTR_EQ(test, f->pair, NULL);
	KUNIT_EXPECT_EQ(test, f->pm_calls, 0);
}
static void registry_old_handle_never_revives(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct drm_handoff_endpoint *old, *fresh;
	void *pin = NULL;
	int ret;

	KUNIT_ASSERT_EQ(test, nv_drm_handoff_publish(&to_i915(f->dev[0])->nv), 0);
	old = drm_handoff_endpoint_lookup(f->dev[0]);
	KUNIT_ASSERT_FALSE(test, IS_ERR(old));
	nv_drm_handoff_unpublish(&to_i915(f->dev[0])->nv);
	KUNIT_EXPECT_FALSE(test, drm_handoff_endpoint_available(old));
	ret = nv_drm_handoff_publish(&to_i915(f->dev[0])->nv);
	KUNIT_EXPECT_EQ(test, ret, 0);
	fresh = drm_handoff_endpoint_lookup(f->dev[0]);
	KUNIT_EXPECT_FALSE(test, IS_ERR(fresh));
	if (!IS_ERR(fresh)) {
		KUNIT_EXPECT_PTR_NE(test, fresh, old);
		KUNIT_EXPECT_TRUE(test, drm_handoff_endpoint_available(fresh));
		drm_handoff_endpoint_put(fresh);
	}
	KUNIT_EXPECT_EQ(test, drm_handoff_endpoint_pin(old, f->file[0],
		endpoint_epoch(test), f->fb[0], &pin), -ENODEV);
	KUNIT_EXPECT_PTR_EQ(test, pin, NULL);
	KUNIT_EXPECT_EQ(test, f->pm_calls, 0);
	drm_handoff_endpoint_put(old);
}
static void registry_own_unpublish_during_pm_unwinds(struct kunit *test)
{
	struct fixture *f = test->priv;

	KUNIT_ASSERT_EQ(test, publish_driver_pair(f), 0);
	f->withdraw_on_pm_call = 1;
	f->withdraw_index = 0;
	KUNIT_EXPECT_EQ(test, acquire_registered_pair(f), -ENODEV);
	KUNIT_EXPECT_PTR_EQ(test, f->pair, NULL);
	KUNIT_EXPECT_EQ(test, f->pm_calls, 1);
	KUNIT_EXPECT_EQ(test, atomic_read(&f->parent->power.usage_count), 1);
	KUNIT_EXPECT_EQ(test, atomic_read(&to_i915(f->dev[0])->kapi.refs), 1);
}
static void registry_peer_unpublish_during_pm_unwinds_pair(struct kunit *test)
{
	struct fixture *f = test->priv;

	KUNIT_ASSERT_EQ(test, publish_driver_pair(f), 0);
	f->withdraw_on_pm_call = 2;
	f->withdraw_index = 0;
	KUNIT_EXPECT_EQ(test, acquire_registered_pair(f), -ENODEV);
	KUNIT_EXPECT_PTR_EQ(test, f->pair, NULL);
	KUNIT_EXPECT_EQ(test, f->pm_calls, 2);
	KUNIT_EXPECT_EQ(test, atomic_read(&f->parent->power.usage_count), 1);
	KUNIT_EXPECT_EQ(test, to_i915(f->dev[1])->handoff.borrowers, 0U);
	KUNIT_EXPECT_EQ(test, file_count(f->file[0]), 2L);
	KUNIT_EXPECT_EQ(test, file_count(f->file[1]), 2L);
}
static void registry_i915_retire_withdraws_endpoint(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct drm_handoff_endpoint *ep, *missing;

	KUNIT_ASSERT_EQ(test, i915_handoff_publish(to_i915(f->dev[1])), 0);
	ep = drm_handoff_endpoint_lookup(f->dev[1]);
	KUNIT_ASSERT_FALSE(test, IS_ERR(ep));
	i915_handoff_retire(to_i915(f->dev[1]));
	KUNIT_EXPECT_FALSE(test, drm_handoff_endpoint_available(ep));
	missing = drm_handoff_endpoint_lookup(f->dev[1]);
	KUNIT_EXPECT_TRUE(test, IS_ERR(missing));
	if (!IS_ERR(missing))
		drm_handoff_endpoint_put(missing);
	KUNIT_EXPECT_EQ(test, i915_handoff_publish(to_i915(f->dev[1])), -ESHUTDOWN);
	drm_handoff_endpoint_put(ep);
}
static void registry_duplicate_and_wrong_module_rejected(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct drm_handoff_endpoint_ops ops = {
		.owner = THIS_MODULE, .pin = nv_drm_registered_pin,
		.unpin = nv_drm_registered_unpin,
	};
	struct drm_handoff_endpoint *duplicate;

	KUNIT_ASSERT_EQ(test, publish_driver_pair(f), 0);
	KUNIT_EXPECT_EQ(test, nv_drm_handoff_publish(&to_i915(f->dev[0])->nv), -EALREADY);
	KUNIT_EXPECT_EQ(test, i915_handoff_publish(to_i915(f->dev[1])), -EALREADY);
	duplicate = drm_handoff_endpoint_register(f->dev[0], &ops);
	KUNIT_EXPECT_TRUE(test, IS_ERR(duplicate));
	if (!IS_ERR(duplicate))
		drm_handoff_endpoint_unregister(duplicate);
	ops.owner = (struct module *)f;
	duplicate = drm_handoff_endpoint_register(f->dev[0], &ops);
	KUNIT_EXPECT_EQ(test, PTR_ERR(duplicate), -EINVAL);
	if (!IS_ERR(duplicate))
		drm_handoff_endpoint_unregister(duplicate);
}
struct registry_lookup_task {
	struct fixture *fixture;
	struct completion looked_up, proceed, finished;
	u64 epoch;
	int ret;
	bool found;
};
static int registry_lookup_thread(void *data)
{
	struct registry_lookup_task *task = data;
	struct fixture *f = task->fixture;
	struct drm_handoff_endpoint *ep = drm_handoff_endpoint_lookup(f->dev[0]);
	void *pin = NULL;

	task->found = !IS_ERR(ep);
	complete(&task->looked_up);
	wait_for_completion(&task->proceed);
	if (IS_ERR(ep)) {
		task->ret = PTR_ERR(ep);
	} else {
		task->ret = drm_handoff_endpoint_pin(ep, f->file[0], task->epoch,
						f->fb[0], &pin);
		drm_handoff_endpoint_unpin(ep, pin);
		drm_handoff_endpoint_put(ep);
	}
	complete(&task->finished);
	while (!kthread_should_stop()) {
		set_current_state(TASK_INTERRUPTIBLE);
		if (!kthread_should_stop())
			schedule();
	}
	__set_current_state(TASK_RUNNING);
	return 0;
}
static void registry_lookup_survives_concurrent_unpublish(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct registry_lookup_task task = { .fixture = f, .epoch = endpoint_epoch(test) };
	struct task_struct *thread;

	KUNIT_ASSERT_EQ(test, nv_drm_handoff_publish(&to_i915(f->dev[0])->nv), 0);
	init_completion(&task.looked_up);
	init_completion(&task.proceed);
	init_completion(&task.finished);
	thread = kthread_run(registry_lookup_thread, &task, "dmux-registry-lookup");
	KUNIT_ASSERT_FALSE(test, IS_ERR(thread));
	KUNIT_EXPECT_NE(test, wait_for_completion_timeout(&task.looked_up, HZ), 0UL);
	KUNIT_EXPECT_TRUE(test, task.found);
	nv_drm_handoff_unpublish(&to_i915(f->dev[0])->nv);
	complete(&task.proceed);
	KUNIT_EXPECT_NE(test, wait_for_completion_timeout(&task.finished, HZ), 0UL);
	kthread_stop(thread);
	KUNIT_EXPECT_EQ(test, task.ret, -ENODEV);
	KUNIT_EXPECT_EQ(test, f->pm_calls, 0);
}
/* These execute the driver's actual preflight/publication bodies. They do
 * not exercise NVRM's physical suspend, firmware or a real display switch.
 */
static void nvidia_suspend_refuses_live_borrower(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct nv_drm_device *a = &to_i915(f->dev[0])->nv;
	struct nv_drm_device *b = &to_i915(f->dev[1])->nv;

	KUNIT_ASSERT_EQ(test, nv_drm_handoff_pin_get(f->dev[1], f->file[1],
		endpoint_epoch(test), f->fb[1], &f->pin), 0);
	KUNIT_EXPECT_FALSE(test, nv_drm_handoff_prepare_suspend());
	KUNIT_EXPECT_FALSE(test, a->handoff_blocked);
	KUNIT_EXPECT_FALSE(test, b->handoff_blocked);
	KUNIT_EXPECT_EQ(test, a->handoff_generation, 1ULL);
	KUNIT_EXPECT_EQ(test, b->handoff_borrowers, 1U);
	nv_drm_handoff_pin_put(f->pin);
	f->pin = NULL;
	KUNIT_EXPECT_TRUE(test, nv_drm_handoff_prepare_suspend());
}
struct nv_lock_task {
	struct mutex *lock;
	struct completion held, release;
};
static int nv_hold_lock(void *data)
{
	struct nv_lock_task *task = data;
	mutex_lock(task->lock);
	complete(&task->held);
	wait_for_completion(&task->release);
	mutex_unlock(task->lock);
	while (!kthread_should_stop()) {
		set_current_state(TASK_INTERRUPTIBLE);
		if (!kthread_should_stop())
			schedule();
	}
	__set_current_state(TASK_RUNNING);
	return 0;
}
static void nvidia_suspend_contention_leaves_gates_open(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct nv_drm_device *a = &to_i915(f->dev[0])->nv;
	struct nv_drm_device *b = &to_i915(f->dev[1])->nv;
	bool ready;
	struct nv_lock_task task = { .lock = &b->lock };
	struct task_struct *thread;

	init_completion(&task.held);
	init_completion(&task.release);
	thread = kthread_run(nv_hold_lock, &task, "dmux-nv-lock");
	KUNIT_ASSERT_FALSE(test, IS_ERR(thread));
	KUNIT_EXPECT_NE(test, wait_for_completion_timeout(&task.held, HZ), 0UL);
	ready = nv_drm_handoff_prepare_suspend();
	complete(&task.release);
	kthread_stop(thread);
	KUNIT_EXPECT_FALSE(test, ready);
	KUNIT_EXPECT_FALSE(test, a->handoff_blocked);
	KUNIT_EXPECT_FALSE(test, b->handoff_blocked);
	KUNIT_EXPECT_EQ(test, a->handoff_generation, 1ULL);
	KUNIT_ASSERT_TRUE(test, mutex_trylock(&a->lock));
	mutex_unlock(&a->lock);
}
static void nvidia_resume_publishes_new_identity(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct nv_drm_device *a = &to_i915(f->dev[0])->nv;
	struct drm_handoff_endpoint *old, *fresh;
	void *pin = NULL;
	bool ready;

	KUNIT_ASSERT_EQ(test, nv_drm_handoff_publish(a), 0);
	old = drm_handoff_endpoint_lookup(f->dev[0]);
	KUNIT_ASSERT_FALSE(test, IS_ERR(old));
	KUNIT_EXPECT_TRUE(test, nv_drm_handoff_prepare_suspend());
	KUNIT_EXPECT_TRUE(test, nv_drm_handoff_prepare_suspend());
	KUNIT_EXPECT_EQ(test, a->handoff_generation, 2ULL);
	KUNIT_EXPECT_EQ(test, nv_drm_handoff_pin_get(f->dev[0], f->file[0],
		endpoint_epoch(test), f->fb[0], &f->pin), -EBUSY);
	KUNIT_EXPECT_EQ(test, f->pm_calls, 0);
	nv_drm_handoff_resume_complete(true);
	ready = !a->handoff_blocked;
	KUNIT_EXPECT_TRUE(test, ready);
	fresh = drm_handoff_endpoint_lookup(f->dev[0]);
	KUNIT_EXPECT_FALSE(test, IS_ERR(fresh));
	KUNIT_EXPECT_PTR_NE(test, fresh, old);
	KUNIT_EXPECT_EQ(test, drm_handoff_endpoint_pin(old, f->file[0],
		endpoint_epoch(test), f->fb[0], &pin), -ENODEV);
	drm_handoff_endpoint_put(old);
	if (!IS_ERR(fresh))
		drm_handoff_endpoint_put(fresh);
	KUNIT_EXPECT_EQ(test, nv_drm_handoff_pin_get(f->dev[0], f->file[0],
		endpoint_epoch(test), f->fb[0], &f->pin), 0);
}
static void nvidia_suspend_generation_exhaustion(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct nv_drm_device *a = &to_i915(f->dev[0])->nv;
	struct nv_drm_device *b = &to_i915(f->dev[1])->nv;

	b->handoff_generation = U64_MAX;
	KUNIT_EXPECT_FALSE(test, nv_drm_handoff_prepare_suspend());
	KUNIT_EXPECT_FALSE(test, a->handoff_blocked);
	KUNIT_EXPECT_EQ(test, a->handoff_generation, 1ULL);
	KUNIT_EXPECT_EQ(test, b->handoff_generation, U64_MAX);
}
static void nvidia_suspend_during_pm_invalidates_pin(struct kunit *test)
{
	struct fixture *f = test->priv;
	f->nvidia_suspend_cycle_on_pm = true;
	KUNIT_EXPECT_EQ(test, nv_drm_handoff_pin_get(f->dev[0], f->file[0],
		endpoint_epoch(test), f->fb[0], &f->pin), -ESTALE);
	KUNIT_EXPECT_PTR_EQ(test, f->pin, NULL);
	KUNIT_EXPECT_EQ(test, to_i915(f->dev[0])->nv.handoff_borrowers, 0U);
	KUNIT_EXPECT_EQ(test, atomic_read(&f->parent->power.usage_count), 1);
}
static void nvidia_resume_completion_requires_success_and_final_depth(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct nv_drm_device *a = &to_i915(f->dev[0])->nv;
	struct drm_handoff_endpoint *ep;

	KUNIT_ASSERT_EQ(test, nv_drm_handoff_publish(a), 0);
	KUNIT_ASSERT_TRUE(test, nv_drm_handoff_prepare_suspend());
	nv_drm_suspend_count = 1;
	nv_drm_handoff_resume_complete(true);
	KUNIT_EXPECT_TRUE(test, a->handoff_blocked);
	KUNIT_EXPECT_PTR_EQ(test, a->handoff_endpoint, NULL);
	nv_drm_suspend_count = 0;
	nv_drm_handoff_resume_complete(false);
	KUNIT_EXPECT_TRUE(test, a->handoff_blocked);
	KUNIT_EXPECT_PTR_EQ(test, a->handoff_endpoint, NULL);
	ep = drm_handoff_endpoint_lookup(f->dev[0]);
	KUNIT_EXPECT_TRUE(test, IS_ERR(ep));
	if (!IS_ERR(ep))
		drm_handoff_endpoint_put(ep);
	KUNIT_EXPECT_TRUE(test, a->handoff_resume_failed);
	/* A later PM cycle returning success cannot rehabilitate a revoked
	 * private instance, even if its NVKMS device list is now empty.
	 */
	KUNIT_EXPECT_TRUE(test, nv_drm_handoff_prepare_suspend());
	/* The production callback logs the expected refusal to republish. */
	nv_drm_handoff_resume_complete(true);
	KUNIT_EXPECT_TRUE(test, a->handoff_blocked);
	KUNIT_EXPECT_PTR_EQ(test, a->handoff_endpoint, NULL);
	KUNIT_EXPECT_EQ(test, nv_drm_handoff_pin_get(f->dev[0], f->file[0],
		endpoint_epoch(test), f->fb[0], &f->pin), -EIO);
}
static void submit_return_switch(struct kunit *test, struct dmux_drm_panel_route *route)
{
	struct fixture *f = test->priv;
	struct drm_crtc_commit disabled = {};
	struct drm_crtc_state off = { .commit = &disabled };
	struct drm_crtc *source = kunit_kzalloc(test, sizeof(*source), GFP_KERNEL);
	u32 status;

	KUNIT_ASSERT_NOT_NULL(test, source);
	source->dev = route->nv_panel->dev;
	source->state = &off;
	off.crtc = disabled.crtc = source;
	drm_modeset_lock_init(&source->mutex);
	init_completion(&disabled.hw_done);
	init_completion(&disabled.cleanup_done);
	complete_all(&disabled.hw_done);
	complete_all(&disabled.cleanup_done);
	f->expect_integrated = true;
	KUNIT_EXPECT_EQ(test, dmux_drm_submit_mux_switch(f->pair, source, &disabled,
			route, &status), 0);
	KUNIT_EXPECT_EQ(test, status, 0x1234U);
	KUNIT_EXPECT_TRUE(test, route->intel_aux_held);
	f->expect_integrated = false;
	drm_modeset_lock_fini(&source->mutex);
}

static void drain_requires_exact_disabled_commit(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct mock_dev *nv = to_i915(f->dev[0]);
	struct mock_dev *intel = to_i915(f->dev[1]);
	struct drm_crtc *crtc, *destination;
	struct drm_crtc_state idle = {};
	struct drm_crtc_commit commit = {};
	struct drm_crtc_commit newer = {};
	struct drm_crtc_state state = { .commit = &commit };
	struct dmux_drm_source_guard guard = {};
	struct drm_connector *panel;
	struct dmux_drm_panel_route route = { .display = 0x2000, .acpi_id = 0x8000a450 };
	struct drm_dp_aux *aux;
	u32 rm_status;
	bool discrete;

	KUNIT_ASSERT_EQ(test, nv_drm_handoff_publish(&nv->nv), 0);
	KUNIT_ASSERT_EQ(test, i915_handoff_publish(intel), 0);
	KUNIT_ASSERT_EQ(test, dmux_drm_registered_pins_get(f->owner, f->dev[0],
		f->fb[0], f->dev[1], f->fb[1], &f->pair), 0);

	crtc = kunit_kzalloc(test, sizeof(*crtc), GFP_KERNEL);
	KUNIT_ASSERT_NOT_NULL(test, crtc);
	destination = kunit_kzalloc(test, sizeof(*destination), GFP_KERNEL);
	KUNIT_ASSERT_NOT_NULL(test, destination);
	destination->dev = f->dev[0];
	destination->state = &idle;
	drm_modeset_lock_init(&destination->mutex);
	panel = kunit_kzalloc(test, sizeof(*panel), GFP_KERNEL);
	KUNIT_ASSERT_NOT_NULL(test, panel);
	panel->dev = f->dev[0];
	panel->connector_type = DRM_MODE_CONNECTOR_eDP;
	route.nv_panel = panel;
	route.intel_panel = kunit_kzalloc(test, sizeof(*route.intel_panel), GFP_KERNEL);
	aux = kunit_kzalloc(test, sizeof(*aux), GFP_KERNEL);
	KUNIT_ASSERT_NOT_NULL(test, route.intel_panel);
	KUNIT_ASSERT_NOT_NULL(test, aux);
	aux->drm_dev = f->dev[1];
	drm_dp_aux_init(aux);
	route.intel_panel->dev = f->dev[1];
	route.intel_panel->connector_type = DRM_MODE_CONNECTOR_eDP;
	route.intel_panel->ddc = &aux->ddc;
	crtc->dev = f->dev[1];
	crtc->state = &state;
	state.crtc = crtc;
	commit.crtc = crtc;
	newer.crtc = crtc;
	drm_modeset_lock_init(&crtc->mutex);
	init_completion(&commit.hw_done);
	init_completion(&commit.cleanup_done);
	complete_all(&commit.hw_done);
	KUNIT_EXPECT_EQ(test, dmux_drm_wait_crtc_disabled(f->pair, crtc, &commit, 1),
			-ETIMEDOUT);
	KUNIT_EXPECT_EQ(test, dmux_drm_source_begin(f->pair, crtc, &commit, &guard),
			-EAGAIN);
	complete_all(&commit.cleanup_done);
	if (drm_modeset_lock(&crtc->mutex, NULL) == 0) {
		KUNIT_EXPECT_EQ(test, dmux_drm_wait_crtc_disabled(f->pair, crtc, &commit, 1),
				-EAGAIN);
		drm_modeset_unlock(&crtc->mutex);
	} else {
		KUNIT_FAIL(test, "could not acquire the CRTC KUnit lock");
	}
	KUNIT_EXPECT_EQ(test, dmux_drm_wait_crtc_disabled(f->pair, crtc, &commit, 1), 0);
	KUNIT_ASSERT_EQ(test, dmux_drm_source_begin(f->pair, crtc, &commit, &guard), 0);
	KUNIT_EXPECT_TRUE(test, mutex_is_locked(&f->dev[0]->master_mutex));
	KUNIT_EXPECT_TRUE(test, mutex_is_locked(&f->dev[1]->master_mutex));
	KUNIT_EXPECT_TRUE(test, ww_mutex_is_locked(&crtc->mutex.mutex));
	KUNIT_EXPECT_EQ(test, dmux_drm_source_begin(f->pair, crtc, &commit, &guard),
			-EBUSY);
	dmux_drm_source_end(&guard);
	KUNIT_EXPECT_FALSE(test, mutex_is_locked(&f->dev[0]->master_mutex));
	KUNIT_EXPECT_FALSE(test, mutex_is_locked(&f->dev[1]->master_mutex));
	KUNIT_EXPECT_FALSE(test, ww_mutex_is_locked(&crtc->mutex.mutex));
	KUNIT_EXPECT_EQ(test, dmux_drm_read_mux_route(f->pair, panel, 0x2000, &discrete), 0);
	KUNIT_EXPECT_TRUE(test, discrete);
	KUNIT_EXPECT_EQ(test, dmux_drm_read_mux_route(f->pair, panel, 0x1000, &discrete), 0);
	KUNIT_EXPECT_FALSE(test, discrete);
	KUNIT_EXPECT_EQ(test, dmux_drm_read_mux_route(f->pair, panel, 0x4000, &discrete),
			-EAGAIN);
	KUNIT_EXPECT_EQ(test, dmux_drm_submit_mux_switch(f->pair, crtc, &commit,
			&route, &rm_status), -ENODATA);
	commit.handoff_psr_exit = -ETIMEDOUT;
	KUNIT_EXPECT_EQ(test, dmux_drm_submit_mux_switch(f->pair, crtc, &commit,
			&route, &rm_status), -ETIMEDOUT);
	KUNIT_EXPECT_EQ(test, rm_status, 0U);
	commit.handoff_psr_exit = 1;
	route.acpi_id = 0x8000a451;
	KUNIT_EXPECT_EQ(test, dmux_drm_validate_panel_route(f->pair, &route, &discrete), -ESTALE);
	KUNIT_EXPECT_EQ(test, dmux_drm_submit_mux_switch(f->pair, crtc, &commit,
			&route, &rm_status), -ESTALE);
	KUNIT_EXPECT_FALSE(test, route.intel_aux_held);
	route.acpi_id = 0x8000a450;
	/* Driver reads are doubled here; the real DRM/owner lock and lifetime
	 * checks execute. This proves retry semantics, not physical firmware.
	 */
	f->route_read_busy = 2;
	KUNIT_EXPECT_EQ(test, dmux_drm_wait_panel_route(f->pair, &route, &discrete, 200), 0);
	KUNIT_EXPECT_TRUE(test, discrete);
	KUNIT_EXPECT_EQ(test, f->route_read_busy, 0U);
	f->route_read_busy = 100;
	discrete = false;
	KUNIT_EXPECT_EQ(test, dmux_drm_wait_panel_route(f->pair, &route, &discrete, 1),
			-ETIMEDOUT);
	KUNIT_EXPECT_FALSE(test, discrete);
	f->route_read_busy = 0;
	route.acpi_id++;
	KUNIT_EXPECT_EQ(test, dmux_drm_wait_panel_route(f->pair, &route, &discrete, 100),
			-ESTALE);
	route.acpi_id--;
	KUNIT_EXPECT_EQ(test, dmux_drm_wait_panel_route(f->pair, &route, &discrete, 0),
			-EINVAL);
	mutex_lock(&aux->hw_mutex);
	KUNIT_EXPECT_EQ(test, dmux_drm_submit_mux_switch(f->pair, crtc, &commit,
			&route, &rm_status), -EAGAIN);
	mutex_unlock(&aux->hw_mutex);
	KUNIT_EXPECT_FALSE(test, route.intel_aux_held);
	KUNIT_EXPECT_EQ(test, dmux_drm_run_mux_phase(f->pair, crtc, &commit,
			&route, destination, true, &rm_status), -EBUSY);
	KUNIT_EXPECT_EQ(test, dmux_drm_run_mux_phase(f->pair, crtc, &commit,
			&route, destination, false, &rm_status), -ESTALE);
	idle.active = true;
	KUNIT_EXPECT_EQ(test, dmux_drm_run_mux_phase(f->pair, crtc, &commit,
			&route, destination, false, &rm_status), -EBUSY);
	idle.active = false;
	f->route_read_busy = 100;
	KUNIT_EXPECT_EQ(test, dmux_drm_wait_mux_phase_admission(f->pair, crtc, &commit,
			&route, destination, false, &rm_status, 1), -ETIMEDOUT);
	KUNIT_EXPECT_EQ(test, f->phase_calls, 0U);
	f->change_route_on_read = f->route_reads + 1;
	f->route_read_busy = 2;
	KUNIT_EXPECT_EQ(test, dmux_drm_wait_mux_phase_admission(f->pair, crtc, &commit,
			&route, destination, false, &rm_status, 200), 0);
	KUNIT_EXPECT_EQ(test, f->route_read_busy, 0U);
	KUNIT_EXPECT_EQ(test, rm_status, 0x12U);
	KUNIT_EXPECT_PTR_EQ(test, aux->handoff_owner, &route);
	f->change_route_on_read = f->route_reads + 1;
	KUNIT_EXPECT_EQ(test, dmux_drm_run_mux_phase(f->pair, crtc, &commit,
			&route, destination, true, &rm_status), -ESTALE);
	KUNIT_EXPECT_EQ(test, f->phase_calls, 1U);
	f->accept_switch = true;
    f->switch_admission_busy = 100;
    KUNIT_EXPECT_EQ(test, dmux_drm_wait_mux_switch_admission(f->pair, crtc,
            &commit, &route, &rm_status, 1), -ETIMEDOUT);
    KUNIT_EXPECT_EQ(test, f->switch_submissions, 0U);
    f->switch_admission_busy = 2;
    KUNIT_ASSERT_EQ(test, dmux_drm_wait_mux_switch_admission(f->pair, crtc,
            &commit, &route, &rm_status, 200), 0);
    KUNIT_EXPECT_EQ(test, f->switch_admission_busy, 0U);
    KUNIT_EXPECT_EQ(test, f->switch_submissions, 1U);
	KUNIT_EXPECT_PTR_EQ(test, aux->handoff_owner, &route);
	/* Nonzero RM status must stop after one refusal, not retry firmware. */
	f->phase_admission_busy = 2;
	f->phase_refusal_status = 0x99;
	KUNIT_EXPECT_EQ(test, dmux_drm_wait_mux_phase_admission(f->pair, crtc, &commit,
			&route, destination, true, &rm_status, 200), -EAGAIN);
	KUNIT_EXPECT_EQ(test, f->phase_admission_busy, 1U);
	KUNIT_EXPECT_EQ(test, f->phase_calls, 1U);
	f->phase_refusal_status = 0;
	f->phase_admission_busy = 2;
	f->route_read_busy = 2;
	KUNIT_EXPECT_EQ(test, dmux_drm_wait_mux_phase_admission(f->pair, crtc, &commit,
			&route, destination, true, &rm_status, 200), 0);
	KUNIT_EXPECT_EQ(test, f->route_read_busy, 0U);
	KUNIT_EXPECT_EQ(test, f->phase_calls, 2U);
	dmux_drm_pins_put(f->pair);
	f->pair = NULL;
	KUNIT_ASSERT_EQ(test, dmux_drm_registered_pins_get(f->owner, f->dev[0],
		f->fb[0], f->dev[1], f->fb[1], &f->pair), 0);
	KUNIT_EXPECT_EQ(test, dmux_drm_reopen_intel_aux(f->pair, &route), -ESTALE);
	KUNIT_EXPECT_TRUE(test, route.intel_aux_held);
	submit_return_switch(test, &route);
	f->change_route_on_read = f->route_reads + 1;
	mutex_lock(&aux->hw_mutex);
	KUNIT_EXPECT_EQ(test, dmux_drm_reopen_intel_aux(f->pair, &route), -EAGAIN);
	mutex_unlock(&aux->hw_mutex);
	KUNIT_EXPECT_PTR_EQ(test, aux->handoff_owner, &route);
	f->change_route_on_read = f->route_reads + 1;
	KUNIT_EXPECT_EQ(test, dmux_drm_reopen_intel_aux(f->pair, &route), 0);
	KUNIT_EXPECT_PTR_EQ(test, aux->handoff_owner, NULL);
	KUNIT_EXPECT_FALSE(test, route.intel_aux_held);
	f->accept_switch = false;
    f->switch_submissions = 0;
    KUNIT_EXPECT_EQ(test, dmux_drm_wait_mux_switch_admission(f->pair, crtc,
            &commit, &route, &rm_status, 200), -ENOTRECOVERABLE);
    KUNIT_EXPECT_EQ(test, f->switch_submissions, 1U);
	KUNIT_EXPECT_EQ(test, rm_status, 0x1234U);
	KUNIT_EXPECT_TRUE(test, route.uncertain);
	KUNIT_EXPECT_PTR_EQ(test, aux->handoff_owner, &route);
	KUNIT_EXPECT_EQ(test, dmux_drm_reopen_intel_aux(f->pair, &route), -ENOTRECOVERABLE);
	KUNIT_EXPECT_EQ(test, dmux_drm_read_mux_route(f->pair, panel, 0x2000, &discrete),
			-ENOTRECOVERABLE);
	KUNIT_EXPECT_EQ(test, dmux_drm_submit_mux_switch(f->pair, crtc, &commit,
			&route, &rm_status), -ENOTRECOVERABLE);
	KUNIT_EXPECT_EQ(test, rm_status, 0U);
	KUNIT_EXPECT_FALSE(test, ww_mutex_is_locked(&crtc->mutex.mutex));
	state.connector_mask = 1;
	KUNIT_EXPECT_EQ(test, dmux_drm_wait_crtc_disabled(f->pair, crtc, &commit, 1),
			-EBUSY);
	KUNIT_EXPECT_EQ(test, dmux_drm_source_begin(f->pair, crtc, &commit, &guard),
			-EBUSY);
	state.connector_mask = 0;
	state.commit = &newer;
	KUNIT_EXPECT_EQ(test, dmux_drm_wait_crtc_disabled(f->pair, crtc, &commit, 1),
			-ESTALE);
	KUNIT_EXPECT_EQ(test, dmux_drm_source_begin(f->pair, crtc, &commit, &guard),
			-ESTALE);
	KUNIT_EXPECT_EQ(test, dmux_drm_submit_mux_switch(f->pair, crtc, &commit,
			&route, &rm_status), -ESTALE);
	KUNIT_EXPECT_EQ(test, rm_status, 0U);
	state.commit = &commit;
	nv_drm_handoff_unpublish(&nv->nv);
	KUNIT_EXPECT_EQ(test, dmux_drm_source_begin(f->pair, crtc, &commit, &guard),
			-ENODEV);
	KUNIT_ASSERT_EQ(test, nv_drm_handoff_publish(&nv->nv), 0);
	dmux_drm_owner_revoke(f->owner);
	KUNIT_EXPECT_EQ(test, dmux_drm_source_begin(f->pair, crtc, &commit, &guard),
			-EACCES);
	KUNIT_EXPECT_FALSE(test, ww_mutex_is_locked(&crtc->mutex.mutex));
	/* Simulate independent recovery before destroying the fixture. */
	KUNIT_EXPECT_EQ(test, drm_dp_aux_handoff_release(route.intel_panel, &route), 0);
	drm_modeset_lock_fini(&destination->mutex);
	drm_modeset_lock_fini(&crtc->mutex);
}
static const struct drm_connector_funcs drain_connector_funcs = {
	.reset = drm_atomic_helper_connector_reset,
	.atomic_duplicate_state = drm_atomic_helper_connector_duplicate_state,
	.atomic_destroy_state = drm_atomic_helper_connector_destroy_state,
};

static int prepare_disable_retry(struct dmux_drm_pins *pins,
	struct drm_connector *connector, struct drm_crtc *crtc,
	struct drm_modeset_acquire_ctx *ctx, struct drm_atomic_commit **state)
{
	int ret;

	for (;;) {
		ret = dmux_drm_prepare_source_disable(pins, connector, crtc, ctx, state);
		if (ret != -EDEADLK)
			return ret;
		ret = drm_modeset_backoff(ctx);
		if (ret)
			return ret;
	}
}

static int submit_disable_retry(struct dmux_drm_pins *pins,
	struct drm_connector *connector, struct drm_crtc *crtc,
	struct drm_crtc_commit **commit)
{
	struct drm_modeset_acquire_ctx ctx;
	int ret;

	drm_modeset_acquire_init(&ctx, 0);
	for (;;) {
		ret = dmux_drm_submit_source_disable(pins, connector, crtc, &ctx, commit);
		if (ret != -EDEADLK)
			break;
		ret = drm_modeset_backoff(&ctx);
		if (ret)
			break;
	}
	drm_modeset_drop_locks(&ctx);
	drm_modeset_acquire_fini(&ctx);
	return ret;
}

static void check_destination_state(struct kunit *test, struct dmux_drm_pins *pins,
	struct drm_connector *panel, struct drm_crtc *crtc, struct drm_framebuffer *fb,
	const struct drm_display_mode *template)
{
	struct drm_display_mode mode = *template;
	struct drm_modeset_acquire_ctx ctx;
	struct drm_atomic_commit *state = NULL;
	struct drm_plane_state *primary;
	int ret;

	drm_modeset_acquire_init(&ctx, 0);
	KUNIT_EXPECT_EQ(test, dmux_drm_prepare_destination(pins, panel, crtc, &mode,
			&ctx, &state), -EINVAL);
	mode.hdisplay = fb->width;
	mode.vdisplay = fb->height;
	for (;;) {
		ret = dmux_drm_prepare_destination(pins, panel, crtc, &mode, &ctx, &state);
		if (ret != -EDEADLK)
			break;
		ret = drm_modeset_backoff(&ctx);
		if (ret)
			break;
	}
	KUNIT_EXPECT_EQ(test, ret, 0);
	if (!ret) {
		KUNIT_EXPECT_EQ(test, nv_drm_handoff_check_scanout(state, fb), 0);
		KUNIT_EXPECT_EQ(test, nv_drm_handoff_check_scanout(state, NULL), -EINVAL);
		primary = drm_atomic_get_new_plane_state(state, crtc->primary);
		KUNIT_EXPECT_PTR_EQ(test, primary->fb, fb);
		KUNIT_EXPECT_PTR_EQ(test, primary->crtc, crtc);
		KUNIT_EXPECT_EQ(test, primary->src_w, fb->width << 16);
		KUNIT_EXPECT_EQ(test, primary->crtc_h, fb->height);
		KUNIT_EXPECT_TRUE(test, drm_atomic_get_new_crtc_state(state, crtc)->active);
		KUNIT_EXPECT_PTR_EQ(test, drm_atomic_get_new_connector_state(state, panel)->crtc, crtc);
		KUNIT_EXPECT_FALSE(test, crtc->state->active);
		KUNIT_EXPECT_PTR_EQ(test, crtc->primary->state->fb, NULL);
		drm_atomic_commit_put(state);
	}
	drm_modeset_drop_locks(&ctx);
	drm_modeset_acquire_fini(&ctx);
}

static void check_restore_admission(struct kunit *test, struct fixture *f,
	struct drm_connector *panel, struct drm_crtc *crtc, const struct drm_display_mode *template)
{
	struct drm_crtc_commit disabled = {}, *restored = NULL;
	struct drm_connector nv = { .dev = f->dev[0], .connector_type = DRM_MODE_CONNECTOR_eDP };
	struct dmux_drm_panel_route route = {
		.intel_panel = panel, .nv_panel = &nv, .display = 0x1000, .acpi_id = 0x8000a450,
	};
	struct drm_display_mode mode = *template;
	struct dmux_drm_destination d = {
		.route = &route, .source = crtc, .crtc = crtc, .panel = panel,
		.disabled = &disabled, .mode = &mode,
	};
	struct drm_modeset_acquire_ctx ctx;
	unsigned int submissions = f->submitted_disables;
	int ret;

	mode.hdisplay = f->fb[1]->width;
	mode.vdisplay = f->fb[1]->height;
	disabled.crtc = crtc;
	init_completion(&disabled.cleanup_done);
	init_completion(&disabled.hw_done);
	complete_all(&disabled.cleanup_done);
	complete_all(&disabled.hw_done);
	drm_modeset_acquire_init(&ctx, 0);
	for (;;) {
		ret = dmux_drm_restore_source(f->pair, &d, &ctx, &restored);
		if (ret != -EDEADLK)
			break;
		ret = drm_modeset_backoff(&ctx);
		if (ret)
			break;
	}
	KUNIT_EXPECT_EQ(test, ret, -ESTALE);
	KUNIT_EXPECT_PTR_EQ(test, restored, NULL);
	drm_modeset_drop_locks(&ctx);
	/* A stack commit is borrowed only for this admission check. */
	crtc->state->commit = &disabled;
	for (;;) {
		ret = dmux_drm_restore_source(f->pair, &d, &ctx, &restored);
		if (ret != -EDEADLK)
			break;
		ret = drm_modeset_backoff(&ctx);
		if (ret)
			break;
	}
	/* Missing Intel PSR proof must stop publication. */
	KUNIT_EXPECT_EQ(test, ret, -ENODATA);
	drm_modeset_drop_locks(&ctx);
	disabled.handoff_psr_exit = 1;
	for (;;) {
		ret = dmux_drm_restore_source(f->pair, &d, &ctx, &restored);
		if (ret != -EDEADLK)
			break;
		ret = drm_modeset_backoff(&ctx);
		if (ret)
			break;
	}
	KUNIT_EXPECT_EQ(test, ret, 0);
	if (restored) {
		KUNIT_EXPECT_PTR_EQ(test, restored->crtc, crtc);
		drm_crtc_commit_put(restored);
	}
	KUNIT_EXPECT_EQ(test, f->submitted_disables, submissions + 1);
	crtc->state->commit = NULL;
	drm_modeset_drop_locks(&ctx);
	drm_modeset_acquire_fini(&ctx);
	f->submitted_disables = submissions;
}

static void submit_disable_with_fault(struct kunit *test, bool revoke, bool nvidia)
{
	struct fixture *f = test->priv;
	unsigned int index = nvidia ? 0 : 1;
	struct drm_device *dev = f->dev[index];
	struct drm_modeset_acquire_ctx ctx;
	struct drm_atomic_commit *state = NULL;
	struct drm_crtc_commit *commit;
	struct drm_crtc *crtc;
	struct drm_plane *plane;
	struct drm_connector *connector;
	struct drm_crtc_state *next;
	struct drm_display_mode *mode;
	int ret;

	KUNIT_ASSERT_EQ(test, nv_drm_handoff_publish(&to_i915(f->dev[0])->nv), 0);
	KUNIT_ASSERT_EQ(test, i915_handoff_publish(to_i915(f->dev[1])), 0);
	KUNIT_ASSERT_EQ(test, dmux_drm_registered_pins_get(f->owner, f->dev[0],
		f->fb[0], f->dev[1], f->fb[1], &f->pair), 0);

	plane = drm_kunit_helper_create_primary_plane(test, dev, NULL, NULL,
						     NULL, 0, NULL);
	KUNIT_ASSERT_NOT_ERR_OR_NULL(test, plane);
	crtc = drm_kunit_helper_create_crtc(test, dev, plane, NULL, NULL, NULL);
	KUNIT_ASSERT_NOT_ERR_OR_NULL(test, crtc);
	connector = drmm_kzalloc(dev, sizeof(*connector), GFP_KERNEL);
	KUNIT_ASSERT_NOT_NULL(test, connector);
	KUNIT_ASSERT_EQ(test, drmm_connector_init(dev, connector, &drain_connector_funcs,
						 DRM_MODE_CONNECTOR_eDP, NULL), 0);
	drm_mode_config_reset(dev);
	KUNIT_ASSERT_NOT_NULL(test, plane->state);
	KUNIT_ASSERT_NOT_NULL(test, crtc->state);
	KUNIT_ASSERT_NOT_NULL(test, connector->state);

	/* Seed the live state. The test does not drive a physical commit. */
	mode = drm_kunit_display_mode_from_cea_vic(test, dev, 1);
	KUNIT_ASSERT_NOT_NULL(test, mode);
	check_destination_state(test, f->pair, connector, crtc, f->fb[index], mode);
	if (!nvidia)
		check_restore_admission(test, f, connector, crtc, mode);
	KUNIT_ASSERT_EQ(test, drm_atomic_set_mode_for_crtc(crtc->state, mode), 0);
	crtc->state->active = true;
	crtc->state->connector_mask = drm_connector_mask(connector);
	crtc->state->plane_mask = drm_plane_mask(plane);
	connector->state->crtc = crtc;
	drm_connector_get(connector);
	plane->state->crtc = crtc;

	drm_modeset_acquire_init(&ctx, 0);
	ret = prepare_disable_retry(f->pair, connector, crtc, &ctx, &state);
	KUNIT_EXPECT_EQ(test, ret, -ESTALE); /* no reserved fb attached yet */
	KUNIT_EXPECT_PTR_EQ(test, state, NULL);
	drm_modeset_drop_locks(&ctx);
	drm_modeset_acquire_fini(&ctx);

	drm_atomic_set_fb_for_plane(plane->state, f->fb[index]);
	crtc->state->connector_mask |= BIT(31);
	drm_modeset_acquire_init(&ctx, 0);
	ret = prepare_disable_retry(f->pair, connector, crtc, &ctx, &state);
	KUNIT_EXPECT_EQ(test, ret, -EBUSY); /* clone detected */
	KUNIT_EXPECT_PTR_EQ(test, state, NULL);
	drm_modeset_drop_locks(&ctx);
	drm_modeset_acquire_fini(&ctx);

	crtc->state->connector_mask = drm_connector_mask(connector);
	drm_modeset_acquire_init(&ctx, 0);
	ret = prepare_disable_retry(f->pair, connector, crtc, &ctx, &state);
	KUNIT_EXPECT_EQ(test, ret, 0);
	if (ret)
		goto out;
	next = drm_atomic_get_new_crtc_state(state, crtc);
	KUNIT_EXPECT_FALSE(test, next->active || next->enable);
	KUNIT_EXPECT_EQ(test, next->connector_mask | next->plane_mask, 0U);
	KUNIT_EXPECT_PTR_EQ(test, drm_atomic_get_new_plane_state(state, plane)->fb, NULL);
	KUNIT_EXPECT_PTR_EQ(test, drm_atomic_get_new_connector_state(state, connector)->crtc, NULL);
	KUNIT_EXPECT_TRUE(test, crtc->state->active);
	KUNIT_EXPECT_PTR_EQ(test, plane->state->fb, f->fb[index]);
	commit = dmux_drm_source_commit_get(state, crtc);
	KUNIT_EXPECT_TRUE(test, IS_ERR(commit));
	if (!IS_ERR(commit))
		drm_crtc_commit_put(commit);
	else
		KUNIT_EXPECT_EQ(test, PTR_ERR(commit), -ENODATA);
	/* Exercise DRM's actual commit allocation and its independent ref. */
	ret = drm_atomic_helper_setup_commit(state, true);
	KUNIT_EXPECT_EQ(test, ret, 0);
	if (!ret) {
		commit = dmux_drm_source_commit_get(state, crtc);
		KUNIT_EXPECT_FALSE(test, IS_ERR(commit));
		if (!IS_ERR(commit)) {
			drm_atomic_commit_put(state);
			state = NULL;
			KUNIT_EXPECT_PTR_EQ(test, commit->crtc, crtc);
			drm_crtc_commit_put(commit);
		}
	}
out:
	if (state)
		drm_atomic_commit_put(state);
	drm_modeset_drop_locks(&ctx);
	drm_modeset_acquire_fini(&ctx);

	if (nvidia) {
		unsigned int refs = drm_framebuffer_read_refcount(f->fb[0]);

		KUNIT_EXPECT_EQ(test, submit_disable_retry(f->pair, connector, crtc, &commit),
				-ENOTRECOVERABLE);
		KUNIT_EXPECT_PTR_EQ(test, commit, NULL);
		KUNIT_EXPECT_FALSE(test, crtc->state->active);
		KUNIT_EXPECT_PTR_EQ(test, plane->state->fb, NULL);
		KUNIT_EXPECT_EQ(test, drm_framebuffer_read_refcount(f->fb[0]), refs);
		KUNIT_EXPECT_EQ(test, f->submitted_disables, 1U);
		/* Model release after independent recovery proves quiescence. */
		dmux_drm_pins_put(f->pair);
		f->pair = NULL;
		KUNIT_EXPECT_EQ(test, drm_framebuffer_read_refcount(f->fb[0]), refs - 2);
		return;
	}

	ret = submit_disable_retry(f->pair, connector, crtc, &commit);
	KUNIT_EXPECT_EQ(test, ret, 0);
	KUNIT_EXPECT_EQ(test, f->submitted_disables, 1U);
	if (commit) {
		KUNIT_EXPECT_PTR_EQ(test, commit->crtc, crtc);
		drm_crtc_commit_put(commit);
	}

	if (revoke) {
		f->revoke_at_commit = true;
		KUNIT_EXPECT_EQ(test, submit_disable_retry(f->pair, connector, crtc, &commit),
				-EACCES);
		KUNIT_EXPECT_PTR_EQ(test, commit, NULL);
		KUNIT_EXPECT_EQ(test, f->submitted_disables, 1U);
	} else {
		unsigned int refs = kref_read(&connector->base.refcount);

		f->omit_commit_ref = true;
		KUNIT_EXPECT_EQ(test, submit_disable_retry(f->pair, connector, crtc, &commit),
				-ENOTRECOVERABLE);
		KUNIT_EXPECT_PTR_EQ(test, commit, NULL);
		KUNIT_EXPECT_EQ(test, kref_read(&connector->base.refcount), refs + 1);
		KUNIT_EXPECT_EQ(test, f->submitted_disables, 2U);
		/* A retry must preserve the first state's references and skip the driver. */
		KUNIT_EXPECT_EQ(test, submit_disable_retry(f->pair, connector, crtc, &commit),
				-ENOTRECOVERABLE);
		KUNIT_EXPECT_PTR_EQ(test, commit, NULL);
		KUNIT_EXPECT_EQ(test, f->submitted_disables, 2U);
		dmux_drm_pins_put(f->pair);
		f->pair = NULL;
		KUNIT_EXPECT_EQ(test, kref_read(&connector->base.refcount), refs);
	}
	drm_atomic_set_fb_for_plane(plane->state, NULL);
	connector->state->crtc = NULL;
	drm_connector_put(connector);
}

static void prepare_disable_detaches_only_pinned_source(struct kunit *test)
{
	submit_disable_with_fault(test, true, false);
}

static void unresolved_disable_retains_atomic_state(struct kunit *test)
{
	submit_disable_with_fault(test, false, false);
}

static void nvidia_unresolved_disable_keeps_published_old_state(struct kunit *test)
{
	submit_disable_with_fault(test, false, true);
}

static int submit_dest_retry(struct dmux_drm_pins *pins, struct dmux_drm_destination *d)
{
	struct drm_modeset_acquire_ctx ctx;
	struct drm_crtc_commit *commit = NULL;
	int ret;

	drm_modeset_acquire_init(&ctx, 0);
	for (;;) {
		ret = dmux_drm_submit_destination(pins, d, &ctx, &commit);
		if (ret != -EDEADLK)
			break;
		ret = drm_modeset_backoff(&ctx);
		if (ret)
			break;
	}
	drm_modeset_drop_locks(&ctx);
	drm_modeset_acquire_fini(&ctx);
	if (commit)
		drm_crtc_commit_put(commit);
	return ret;
}

struct enable_retry_test {
	struct dmux_drm_pins *pins;
	const struct dmux_drm_destination *dest;
	bool reset_proven;
};

static void enable_ref(void *data) {}
static void enable_request(void *data, const struct dmux_request *request) {}
static void enable_unpin(void *data, void *pins) {}
static int enable_validate(void *data, const struct dmux_request *request, enum dmux_route route)
{
	return 0;
}

static int enable_pin(void *data, const struct dmux_request *request, void **pins)
{
	*pins = ((struct enable_retry_test *)data)->pins;
	return 0;
}

static int enable_reset(void *data, void *pins)
{
	return ((struct enable_retry_test *)data)->reset_proven ? 0 : -EBUSY;
}

static int enable_step(void *data, void *pins, const struct dmux_request *request,
	enum dmux_stage stage, enum dmux_route route, const struct dmux_ticket *ticket,
	struct dmux_reply *reply)
{
	struct enable_retry_test *retry = data;
	struct drm_crtc_commit *commit;
	int ret;

	reply->route = route;
	if (stage != DMUX_ENABLE)
		return 0;
	ret = dmux_drm_enable_destination(pins, retry->dest, ticket, 35, &commit);
	if (commit)
		drm_crtc_commit_put(commit);
	return ret;
}

static void check_enable_retry_timeout(struct kunit *test, struct fixture *f,
	const struct dmux_drm_destination *dest)
{
	struct enable_retry_test retry = { .pins = f->pair, .dest = dest };
	struct dmux_ops ops = {
		.get_provider = enable_ref, .put_provider = enable_ref,
		.get_request = enable_request, .put_request = enable_request,
		.validate = enable_validate, .pin = enable_pin, .unpin = enable_unpin,
		.step = enable_step, .reset_safe = enable_reset,
		.plan_validated = true,
		.plan = {
			{ DMUX_PREPARE, DMUX_PRE, DMUX_QUIESCE, DMUX_SWITCH,
			  DMUX_VERIFY_ROUTE, DMUX_ENABLE, DMUX_POST, DMUX_QUERY, DMUX_PRESENT },
			{ DMUX_PREPARE, DMUX_PRE, DMUX_QUIESCE, DMUX_SWITCH,
			  DMUX_VERIFY_ROUTE, DMUX_ENABLE, DMUX_POST, DMUX_QUERY, DMUX_PRESENT },
		},
	};
	struct dmux_request request = { .generation = 1, .target = DMUX_B, .owner = f };
	struct dmux_snapshot result;
	struct dmux_group *group;
	struct dmux_tx *tx;
	int ret;

	group = dmux_group_create(&ops, &retry, DMUX_A, 1);
	KUNIT_ASSERT_NOT_ERR_OR_NULL(test, group);
	ret = dmux_submit(group, &request, &tx);
	KUNIT_EXPECT_EQ(test, ret, 0);
	if (!ret) {
		KUNIT_EXPECT_EQ(test, dmux_wait(tx, MAX_SCHEDULE_TIMEOUT), 0);
		dmux_snapshot(tx, &result);
		KUNIT_EXPECT_EQ(test, result.state, DMUX_HELD);
		KUNIT_EXPECT_EQ(test, result.status, -ENOTRECOVERABLE);
		KUNIT_EXPECT_TRUE(test, result.pins_held);
		KUNIT_EXPECT_GT(test, f->link_requests, 1U);
		KUNIT_EXPECT_EQ(test, dmux_release_after_reset(group), -EBUSY);
		retry.reset_proven = true;
		KUNIT_EXPECT_EQ(test, dmux_release_after_reset(group), 0);
		dmux_tx_put(tx);
	}
	KUNIT_EXPECT_EQ(test, dmux_group_destroy(group), 0);
}

static void check_destination(struct kunit *test, bool retry_timeout)
{
	struct fixture *f = test->priv;
	struct drm_device *dev = f->dev[0];
	struct drm_crtc_commit disabled = {};
	struct drm_crtc_state off = { .commit = &disabled };
	struct dmux_drm_panel_route route = { .display = 0x2000, .acpi_id = 0x8000a450 };
	struct dmux_drm_destination d = { .disabled = &disabled, .route = &route };
	struct drm_dp_aux *aux;
	struct drm_display_mode *mode;
	struct drm_plane *plane;

	KUNIT_ASSERT_EQ(test, nv_drm_handoff_publish(&to_i915(dev)->nv), 0);
	KUNIT_ASSERT_EQ(test, i915_handoff_publish(to_i915(f->dev[1])), 0);
	KUNIT_ASSERT_EQ(test, dmux_drm_registered_pins_get(f->owner, dev,
		f->fb[0], f->dev[1], f->fb[1], &f->pair), 0);
	d.source = kunit_kzalloc(test, sizeof(*d.source), GFP_KERNEL);
	KUNIT_ASSERT_NOT_NULL(test, d.source);
	d.source->dev = f->dev[1];
	d.source->state = &off;
	off.crtc = disabled.crtc = d.source;
	drm_modeset_lock_init(&d.source->mutex);
	init_completion(&disabled.hw_done);
	init_completion(&disabled.cleanup_done);
	plane = drm_kunit_helper_create_primary_plane(test, dev, NULL, NULL, NULL, 0, NULL);
	KUNIT_ASSERT_NOT_ERR_OR_NULL(test, plane);
	d.crtc = drm_kunit_helper_create_crtc(test, dev, plane, NULL, NULL, NULL);
	KUNIT_ASSERT_NOT_ERR_OR_NULL(test, d.crtc);
	route.nv_panel = d.panel = drmm_kzalloc(dev, sizeof(*d.panel), GFP_KERNEL);
	KUNIT_ASSERT_NOT_NULL(test, d.panel);
	KUNIT_ASSERT_EQ(test, drmm_connector_init(dev, d.panel, &drain_connector_funcs,
		DRM_MODE_CONNECTOR_eDP, NULL), 0);
	drm_mode_config_reset(dev);
	mode = drm_kunit_display_mode_from_cea_vic(test, dev, 1);
	KUNIT_ASSERT_NOT_NULL(test, mode);
	mode->hdisplay = f->fb[0]->width;
	mode->vdisplay = f->fb[0]->height;
	d.mode = mode;
	aux = kunit_kzalloc(test, sizeof(*aux), GFP_KERNEL);
	route.intel_panel = kunit_kzalloc(test, sizeof(*route.intel_panel), GFP_KERNEL);
	KUNIT_ASSERT_NOT_NULL(test, aux);
	KUNIT_ASSERT_NOT_NULL(test, route.intel_panel);
	aux->drm_dev = f->dev[1];
	drm_dp_aux_init(aux);
	route.intel_panel->dev = f->dev[1];
	route.intel_panel->connector_type = DRM_MODE_CONNECTOR_eDP;
	route.intel_panel->ddc = &aux->ddc;
	KUNIT_EXPECT_EQ(test, submit_dest_retry(f->pair, &d), -EAGAIN);
	complete_all(&disabled.cleanup_done);
	complete_all(&disabled.hw_done);
	off.commit = NULL;
	KUNIT_EXPECT_EQ(test, submit_dest_retry(f->pair, &d), -ESTALE);
	KUNIT_EXPECT_EQ(test, f->route_reads, 0U);
	off.commit = &disabled;
	disabled.handoff_psr_exit = -EPROTO;
	KUNIT_EXPECT_EQ(test, submit_dest_retry(f->pair, &d), -EPROTO);
	KUNIT_EXPECT_EQ(test, f->route_reads, 0U);
	disabled.handoff_psr_exit = 1;
	KUNIT_EXPECT_EQ(test, submit_dest_retry(f->pair, &d), -EBUSY);
	KUNIT_ASSERT_EQ(test, drm_dp_aux_handoff_hold(route.intel_panel, &route), 0);
	route.intel_aux_held = true;
	f->change_route_on_read = f->route_reads + 1;
	KUNIT_EXPECT_EQ(test, submit_dest_retry(f->pair, &d), -ESTALE);
	f->change_route_on_read = f->route_reads + 2;
	KUNIT_EXPECT_EQ(test, submit_dest_retry(f->pair, &d), -ESTALE);
	KUNIT_EXPECT_EQ(test, f->link_requests, 0U);
	f->link_status = -EINPROGRESS;
	KUNIT_EXPECT_EQ(test, submit_dest_retry(f->pair, &d), -EINPROGRESS);
	KUNIT_EXPECT_TRUE(test, route.intel_aux_held);
	KUNIT_EXPECT_FALSE(test, route.uncertain);
	if (retry_timeout) {
		check_enable_retry_timeout(test, f, &d);
		KUNIT_EXPECT_FALSE(test, d.crtc->state->active);
		KUNIT_EXPECT_PTR_EQ(test, plane->state->fb, NULL);
	} else {
		f->link_status = 0;
		f->change_route_at_publication = true;
		KUNIT_EXPECT_EQ(test, submit_dest_retry(f->pair, &d), -ENOTRECOVERABLE);
		KUNIT_EXPECT_EQ(test, f->link_requests, 2U);
		KUNIT_EXPECT_FALSE(test, d.crtc->state->active);
		KUNIT_EXPECT_PTR_EQ(test, plane->state->fb, NULL);
	}
	KUNIT_EXPECT_EQ(test, submit_dest_retry(f->pair, &d), -ENOTRECOVERABLE);
	drm_modeset_lock_fini(&d.source->mutex);
	/* Model independent hardware quiescence before the fixture tears down. */
	KUNIT_EXPECT_TRUE(test, route.uncertain);
	KUNIT_EXPECT_EQ(test, dmux_drm_reopen_intel_aux(f->pair, &route), -ENOTRECOVERABLE);
	KUNIT_EXPECT_EQ(test, drm_dp_aux_handoff_release(route.intel_panel, &route), 0);
	f->live_scanout = plane->state->fb;
	dmux_drm_pins_put(f->pair);
	f->pair = NULL;
	drm_atomic_set_fb_for_plane(plane->state, NULL);
	if (d.panel->state->crtc) {
		d.panel->state->crtc = NULL;
		drm_connector_put(d.panel);
	}
}

static void destination_revalidates_route_at_publication(struct kunit *test)
{
	check_destination(test, false);
}

static void pending_destination_timeout_retains_pins(struct kunit *test)
{
	check_destination(test, true);
}

struct aux_fixture {
	struct drm_dp_aux aux;
	unsigned int transfers;
};

static ssize_t count_aux_transfer(struct drm_dp_aux *aux, struct drm_dp_aux_msg *msg)
{
	struct aux_fixture *bus = container_of(aux, struct aux_fixture, aux);

	lockdep_assert_held(&aux->hw_mutex);
	bus->transfers++;
	msg->reply = 0;
	if (msg->request == DP_AUX_NATIVE_READ)
		memset(msg->buffer, 0, msg->size);
	return msg->size;
}

static void aux_hold_excludes_native_and_i2c(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct aux_fixture *bus = kunit_kzalloc(test, sizeof(*bus), GFP_KERNEL);
	struct drm_dp_aux *aux;
	struct drm_connector *panel = kunit_kzalloc(test, sizeof(*panel), GFP_KERNEL);
	u8 byte = 0;
	struct i2c_msg msg = { .addr = 0x50, .len = 1, .buf = &byte };
	unsigned int before;
	int other;

	KUNIT_ASSERT_NOT_NULL(test, bus);
	aux = &bus->aux;
	aux->drm_dev = f->dev[1];
	aux->transfer = count_aux_transfer;
	drm_dp_aux_init(aux);
	KUNIT_ASSERT_EQ(test, drm_dp_dpcd_probe(aux, 0), 0);
	KUNIT_ASSERT_NOT_NULL(test, panel);
	panel->dev = f->dev[1];
	panel->ddc = &aux->ddc;
	KUNIT_EXPECT_EQ(test, drm_dp_aux_handoff_hold(panel, f), -EINVAL);
	panel->connector_type = DRM_MODE_CONNECTOR_eDP;
	before = bus->transfers;
	KUNIT_EXPECT_GT(test, before, 0U);
	i2c_lock_bus(&aux->ddc, I2C_LOCK_SEGMENT);
	KUNIT_EXPECT_EQ(test, drm_dp_aux_handoff_hold(panel, f), -EAGAIN);
	i2c_unlock_bus(&aux->ddc, I2C_LOCK_SEGMENT);
	KUNIT_ASSERT_EQ(test, drm_dp_aux_handoff_hold(panel, f), 0);
	KUNIT_EXPECT_EQ(test, drm_dp_aux_handoff_hold(panel, &other), -EBUSY);
	KUNIT_EXPECT_EQ(test, drm_dp_aux_handoff_release(panel, &other), -ESTALE);
	KUNIT_EXPECT_EQ(test, drm_dp_dpcd_probe(aux, 0), -EBUSY);
	i2c_lock_bus(&aux->ddc, I2C_LOCK_SEGMENT);
	KUNIT_EXPECT_EQ(test, aux->ddc.algo->master_xfer(&aux->ddc, &msg, 1), -EBUSY);
	i2c_unlock_bus(&aux->ddc, I2C_LOCK_SEGMENT);
	KUNIT_EXPECT_EQ(test, bus->transfers, before);
	drm_dp_dpcd_set_powered(aux, false);
	KUNIT_ASSERT_EQ(test, drm_dp_aux_handoff_release(panel, f), 0);
	KUNIT_EXPECT_EQ(test, drm_dp_dpcd_probe(aux, 0), -EBUSY);
	KUNIT_EXPECT_EQ(test, bus->transfers, before);
	drm_dp_dpcd_set_powered(aux, true);
	i2c_lock_bus(&aux->ddc, I2C_LOCK_SEGMENT);
	KUNIT_EXPECT_EQ(test, aux->ddc.algo->master_xfer(&aux->ddc, &msg, 1), 1);
	i2c_unlock_bus(&aux->ddc, I2C_LOCK_SEGMENT);
	KUNIT_EXPECT_GT(test, bus->transfers, before);
}

static int test_vblank_enable(struct drm_crtc *crtc)
{
	return 0;
}

static void test_vblank_disable(struct drm_crtc *crtc)
{
}

static const struct drm_crtc_funcs scanout_crtc_funcs = {
	.atomic_destroy_state = drm_atomic_helper_crtc_destroy_state,
	.atomic_duplicate_state = drm_atomic_helper_crtc_duplicate_state,
	.reset = drm_atomic_helper_crtc_reset,
	.enable_vblank = test_vblank_enable,
	.disable_vblank = test_vblank_disable,
};

struct scanout_wait_task {
	struct dmux_drm_pins *pins;
	struct drm_connector *panel;
	struct drm_crtc *crtc;
	struct drm_crtc_commit *enabled;
	struct completion started, done;
	int result;
};

static int scanout_wait_thread(void *data)
{
	struct scanout_wait_task *task = data;

	complete(&task->started);
	task->result = dmux_drm_wait_scanout(task->pins, task->panel, task->crtc,
					 task->enabled, HZ);
	complete(&task->done);
	/* The waiter calls kthread_stop after observing done. Keep this task
	 * alive until then; completion alone does not retain task_struct.
	 */
	for (;;) {
		set_current_state(TASK_INTERRUPTIBLE);
		if (kthread_should_stop())
			break;
		schedule();
	}
	__set_current_state(TASK_RUNNING);
	return 0;
}

static void synthetic_flip_does_not_prove_scanout(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct drm_device *dev = f->dev[1];
	struct drm_crtc_commit enabled = {};
	struct drm_connector *panel;
	struct drm_plane *primary;
	struct drm_crtc *crtc;
	struct scanout_wait_task task;
	struct task_struct *thread;

	KUNIT_ASSERT_EQ(test, nv_drm_handoff_publish(&to_i915(f->dev[0])->nv), 0);
	KUNIT_ASSERT_EQ(test, i915_handoff_publish(to_i915(dev)), 0);
	KUNIT_ASSERT_EQ(test, dmux_drm_registered_pins_get(f->owner, f->dev[0],
		f->fb[0], dev, f->fb[1], &f->pair), 0);
	primary = drm_kunit_helper_create_primary_plane(test, dev, NULL, NULL, NULL, 0, NULL);
	KUNIT_ASSERT_NOT_ERR_OR_NULL(test, primary);
	crtc = drm_kunit_helper_create_crtc(test, dev, primary, NULL, &scanout_crtc_funcs, NULL);
	KUNIT_ASSERT_NOT_ERR_OR_NULL(test, crtc);
	panel = drmm_kzalloc(dev, sizeof(*panel), GFP_KERNEL);
	KUNIT_ASSERT_NOT_NULL(test, panel);
	KUNIT_ASSERT_EQ(test, drmm_connector_init(dev, panel, &drain_connector_funcs,
						 DRM_MODE_CONNECTOR_eDP, NULL), 0);
	drm_mode_config_reset(dev);
	KUNIT_ASSERT_EQ(test, drm_vblank_init(dev, 1), 0);

	enabled.crtc = crtc;
	init_completion(&enabled.hw_done);
	init_completion(&enabled.flip_done);
	init_completion(&enabled.cleanup_done);
	complete_all(&enabled.hw_done);
	complete_all(&enabled.flip_done);
	complete_all(&enabled.cleanup_done);
	crtc->state->active = true;
	crtc->state->enable = true;
	crtc->state->connector_mask = drm_connector_mask(panel);
	crtc->state->plane_mask = drm_plane_mask(primary);
	panel->state->crtc = crtc;
	drm_connector_get(panel);
	primary->state->crtc = crtc;
	drm_atomic_set_fb_for_plane(primary->state, f->fb[1]);

	/* Exercise real modeset contention. The waiter must remain alive until
	 * the lock is released, then reject the deliberately stale commit.
	 */
	task = (struct scanout_wait_task) {
		.pins = f->pair, .panel = panel, .crtc = crtc, .enabled = &enabled,
	};
	init_completion(&task.started);
	init_completion(&task.done);
	KUNIT_ASSERT_EQ(test, drm_modeset_lock(&dev->mode_config.connection_mutex, NULL), 0);
	thread = kthread_run(scanout_wait_thread, &task, "dmux-scanout-wait");
	if (IS_ERR(thread)) {
		drm_modeset_unlock(&dev->mode_config.connection_mutex);
		KUNIT_FAIL(test, "cannot create scanout waiter");
	} else {
		wait_for_completion(&task.started);
		KUNIT_EXPECT_EQ(test, wait_for_completion_timeout(&task.done, 1), 0UL);
		drm_modeset_unlock(&dev->mode_config.connection_mutex);
		wait_for_completion(&task.done);
		kthread_stop(thread);
		KUNIT_EXPECT_EQ(test, task.result, -ESTALE);
	}
	KUNIT_ASSERT_EQ(test, drm_modeset_lock(&dev->mode_config.connection_mutex, NULL), 0);
	KUNIT_EXPECT_EQ(test, dmux_drm_wait_scanout(f->pair, panel, crtc, &enabled, 1),
			-ETIMEDOUT);
	drm_modeset_unlock(&dev->mode_config.connection_mutex);
	KUNIT_EXPECT_EQ(test, dmux_drm_wait_scanout(f->pair, panel, crtc, &enabled, 1), -ESTALE);
	/* This fake commit lives on the stack. Never release it via kref. */
	crtc->state->commit = &enabled;
	KUNIT_EXPECT_EQ(test, dmux_drm_wait_scanout(f->pair, panel, crtc, &enabled, 1),
			-ETIMEDOUT);
	crtc->state->commit = NULL;
	drm_crtc_vblank_off(crtc);
	drm_atomic_set_fb_for_plane(primary->state, NULL);
	panel->state->crtc = NULL;
	drm_connector_put(panel);
}

static void manual_mode_conversion_validates_input(struct kunit *test)
{
	struct fixture *f = test->priv;
	static const struct drm_mode_config_funcs conversion_funcs = {};
	const struct drm_mode_config_funcs *saved = f->dev[0]->mode_config.funcs;
	struct drm_mode_modeinfo user = {
		.clock = 148500, .hdisplay = 1920, .hsync_start = 2008,
		.hsync_end = 2052, .htotal = 2200, .vdisplay = 1080,
		.vsync_start = 1084, .vsync_end = 1089, .vtotal = 1125,
		.flags = DRM_MODE_FLAG_PHSYNC | DRM_MODE_FLAG_PVSYNC,
	};
	struct drm_display_mode mode = {};
	int ret;

	KUNIT_EXPECT_EQ(test, drm_handoff_mode_from_user(NULL, &mode, &user), -EINVAL);
	user.clock = U32_MAX;
	KUNIT_EXPECT_EQ(test, drm_handoff_mode_from_user(f->dev[0], &mode, &user), -ERANGE);
	user.clock = 148500;
	user.hsync_start = 1;
	KUNIT_EXPECT_EQ(test, drm_handoff_mode_from_user(f->dev[0], &mode, &user), -EINVAL);
	user.hsync_start = 2008;
	f->dev[0]->mode_config.funcs = &conversion_funcs;
	ret = drm_handoff_mode_from_user(f->dev[0], &mode, &user);
	f->dev[0]->mode_config.funcs = saved;
	KUNIT_EXPECT_EQ(test, ret, 0);
	KUNIT_EXPECT_EQ(test, mode.crtc_clock, 148500);
	KUNIT_EXPECT_EQ(test, mode.crtc_hdisplay, 1920);
	KUNIT_EXPECT_EQ(test, mode.crtc_vdisplay, 1080);
}

static void unreserved_publication_respects_handoff_pin(struct kunit *test)
{
	struct fixture *f = test->priv;
	struct nv_drm_device *nv = &container_of(f->dev[0], struct mock_dev, drm)->nv;
	struct drm_atomic_commit *state = drm_atomic_commit_alloc(f->dev[0]);

	KUNIT_ASSERT_NOT_NULL(test, state);
	/* This is the production state-publication helper, including DRM's
	 * actual swap operation. No physical modeset or GPU is modeled here.
	 */
	nv->handoff_borrowers = 1;
	KUNIT_EXPECT_EQ(test, nv_drm_swap_unreserved(nv, state), -EBUSY);
	KUNIT_EXPECT_TRUE(test, mutex_trylock(&nv->lock));
	KUNIT_EXPECT_EQ(test, nv_drm_swap_unreserved(nv, state), -EAGAIN);
	mutex_unlock(&nv->lock);
	nv->handoff_borrowers = 0;
	KUNIT_EXPECT_EQ(test, nv_drm_swap_unreserved(nv, state), 0);
	drm_atomic_commit_put(state);
}

static struct kunit_case cases[] = {
	KUNIT_CASE(unreserved_publication_respects_handoff_pin),
	KUNIT_CASE(manual_mode_conversion_validates_input),
	KUNIT_CASE(synthetic_flip_does_not_prove_scanout),
	KUNIT_CASE(aux_hold_excludes_native_and_i2c),
	KUNIT_CASE(destination_revalidates_route_at_publication),
	KUNIT_CASE(pending_destination_timeout_retains_pins),
	KUNIT_CASE(prepare_disable_detaches_only_pinned_source),
	KUNIT_CASE(unresolved_disable_retains_atomic_state),
	KUNIT_CASE(nvidia_unresolved_disable_keeps_published_old_state),
	KUNIT_CASE(drain_requires_exact_disabled_commit),
	KUNIT_CASE(nvidia_resume_completion_requires_success_and_final_depth),
	KUNIT_CASE(nvidia_suspend_during_pm_invalidates_pin),
	KUNIT_CASE(nvidia_suspend_refuses_live_borrower),
	KUNIT_CASE(nvidia_suspend_contention_leaves_gates_open),
	KUNIT_CASE(nvidia_resume_publishes_new_identity),
	KUNIT_CASE(nvidia_suspend_generation_exhaustion),
	KUNIT_CASE(real_files_retained), KUNIT_CASE(contention_unwinds),
	KUNIT_CASE(active_guard_cannot_be_overwritten),
	KUNIT_CASE(master_drop_reacquire_revokes_old_owner),
	KUNIT_CASE(core_epoch_rejects_reacquire_without_driver_hook),
	KUNIT_CASE(epoch_saturates_and_refuses_new_owners),
	KUNIT_CASE(master_drop_waits_for_active_guard),
	KUNIT_CASE(split_master_is_rejected),
	KUNIT_CASE(render_and_wrong_device_rejected),
	KUNIT_CASE(lessee_master_is_not_panel_authority),
	KUNIT_CASE(unplug_prevents_admission),
	KUNIT_CASE(endpoint_resources_balance), KUNIT_CASE(endpoint_stale_epoch_before_pm),
	KUNIT_CASE(endpoint_revoked_during_pm), KUNIT_CASE(endpoint_pm_failure_unwinds),
	KUNIT_CASE(endpoint_retiring_and_contention_unwind),
	KUNIT_CASE(endpoint_wrong_fb_and_unplug_rejected),
	KUNIT_CASE(endpoint_missing_private_and_unplug_during_pm),
	KUNIT_CASE(pair_balanced_reverse_cleanup),
	KUNIT_CASE(pair_reverse_endpoint_order),
	KUNIT_CASE(pair_second_failure_unwinds_first),
	KUNIT_CASE(pair_revalidates_peer_after_acquisition),
	KUNIT_CASE(pair_unplug_after_acquisition_unwinds),
	KUNIT_CASE(pair_rejects_revoked_owner_before_callbacks),
	KUNIT_CASE(pair_epoch_revalidation_without_revoke_hook),
	KUNIT_CASE(pair_keeps_owner_until_final_cleanup),
	KUNIT_CASE(pair_first_failure_has_no_cleanup_callback),
	KUNIT_CASE(intel_resources_balance),
	KUNIT_CASE(intel_resume_failure_unwinds),
	KUNIT_CASE(intel_tracked_wakeref_failure_unwinds),
	KUNIT_CASE(intel_retirement_during_resume_rejected),
	KUNIT_CASE(intel_suspend_cycle_during_resume_is_stale),
	KUNIT_CASE(intel_master_change_during_resume_is_stale),
	KUNIT_CASE(intel_suspend_rejects_borrower_and_reopens),
	KUNIT_CASE(intel_retire_waits_for_resource_cleanup),
	KUNIT_CASE(mixed_intel_nvidia_pair_balances),
	KUNIT_CASE(mixed_pair_intel_failure_unwinds_nvidia),
	KUNIT_CASE(mixed_pair_reverse_order_balances),
	KUNIT_CASE(intel_counter_exhaustion_does_not_wrap),
	KUNIT_CASE(registered_pair_balances),
	KUNIT_CASE(registered_pair_missing_peer_has_no_pm),
	KUNIT_CASE(registry_old_handle_never_revives),
	KUNIT_CASE(registry_own_unpublish_during_pm_unwinds),
	KUNIT_CASE(registry_peer_unpublish_during_pm_unwinds_pair),
	KUNIT_CASE(registry_i915_retire_withdraws_endpoint),
	KUNIT_CASE(registry_duplicate_and_wrong_module_rejected),
	KUNIT_CASE(registry_lookup_survives_concurrent_unpublish), {}
};
static struct kunit_suite suite = { .name = "dmux-drm", .init = init, .test_cases = cases };
kunit_test_suite(suite);
MODULE_LICENSE("GPL");
