// SPDX-License-Identifier: GPL-2.0-only
#include <linux/atomic.h>
#include <linux/delay.h>
#include <linux/err.h>
#include <linux/jiffies.h>
#include <linux/sched.h>
#include <linux/file.h>
#include <linux/fs.h>
#include <linux/kref.h>
#include <linux/module.h>
#include <linux/slab.h>
#include <drm/drm_atomic.h>
#include <drm/drm_atomic_uapi.h>
#include <drm/drm_connector.h>
#include <drm/drm_auth.h>
#include <drm/drm_crtc.h>
#include <drm/drm_device.h>
#include <drm/drm_drv.h>
#include <drm/drm_file.h>
#include <drm/drm_framebuffer.h>
#include <drm/drm_vblank.h>
#if IS_ENABLED(CONFIG_DRM_DMUX_AUTH_EPOCH)
#include <drm/drm_display_handoff.h>
#include <drm/display/drm_dp_helper.h>
#endif
#include "dmux_drm.h"
#include "dmux_core.h"

struct drm_handoff_endpoint;

struct dmux_drm_owner {
	struct kref ref;
	struct drm_device *dev[2];
	struct file *file[2];
	struct drm_file *priv[2];
	struct drm_master *master[2];
	u64 epoch[2];
	atomic_t revoked;
};
static void owner_free(struct kref *ref)
{
	struct dmux_drm_owner *o = container_of(ref, struct dmux_drm_owner, ref);
	int i;

	for (i = 0; i < 2; i++) {
		if (o->master[i])
			drm_master_put(&o->master[i]);
		/* Final fput can invoke driver release, so never under our locks. */
		fput(o->file[i]);
		drm_dev_put(o->dev[i]);
	}
	kfree(o);
}
bool dmux_drm_owner_same_devices(struct dmux_drm_owner *a, struct dmux_drm_owner *b)
{
	return a && b && a->dev[0] == b->dev[0] && a->dev[1] == b->dev[1];
}
EXPORT_SYMBOL_GPL(dmux_drm_owner_same_devices);

void dmux_drm_owner_get(struct dmux_drm_owner *o) { kref_get(&o->ref); }
EXPORT_SYMBOL_GPL(dmux_drm_owner_get);
void dmux_drm_owner_put(struct dmux_drm_owner *o) { kref_put(&o->ref, owner_free); }
EXPORT_SYMBOL_GPL(dmux_drm_owner_put);
void dmux_drm_owner_revoke(struct dmux_drm_owner *o)
{
	atomic_set(&o->revoked, 1);
}
EXPORT_SYMBOL_GPL(dmux_drm_owner_revoke);

int dmux_drm_begin(struct dmux_drm_owner *o, struct dmux_drm_guard *guard)
{
	int i, ret;

	if (!guard)
		return -EINVAL;
	if (guard->owner)
		return -EBUSY;
	*guard = (struct dmux_drm_guard) {};
	if (!o)
		return -EINVAL;
	if (atomic_read(&o->revoked))
		return -EACCES;
	for (i = 0; i < 2; i++) {
		if (!drm_dev_enter(o->dev[i], &guard->srcu[i])) {
			ret = -ENODEV;
			goto exit_srcu;
		}
	}
	if (!mutex_trylock(&o->dev[0]->master_mutex)) {
		ret = -EAGAIN;
		goto exit_both;
	}
	if (!mutex_trylock(&o->dev[1]->master_mutex)) {
		mutex_unlock(&o->dev[0]->master_mutex);
		ret = -EAGAIN;
		goto exit_both;
	}
	ret = atomic_read(&o->revoked) ? -EACCES : 0;
	for (i = 0; !ret && i < 2; i++) {
		struct drm_file *p = o->priv[i];

		/* master_mutex protects is_master and both master pointers. A
		 * lessee can pass drm_is_current_master, but is insufficient for
		 * routing a panel shared with a different DRM device.
		 */
		if (!p->is_master || !p->master || p->master->lessor ||
		    p->master != o->dev[i]->master ||
		    (o->master[i] && o->master[i] != p->master))
			ret = -EACCES;
#ifdef CONFIG_DRM_DMUX_AUTH_EPOCH
		else if (o->dev[i]->master_epoch == U64_MAX)
			ret = -EOVERFLOW;
		else if (o->master[i] && o->epoch[i] != o->dev[i]->master_epoch)
			ret = -EACCES;
#endif
	}
	if (!ret) {
		dmux_drm_owner_get(o);
		guard->owner = o;
		return 0;
	}
	mutex_unlock(&o->dev[1]->master_mutex);
	mutex_unlock(&o->dev[0]->master_mutex);
exit_both:
	i = 2;
exit_srcu:
	while (i--)
		drm_dev_exit(guard->srcu[i]);
	*guard = (struct dmux_drm_guard) {};
	return ret;
}
EXPORT_SYMBOL_GPL(dmux_drm_begin);
void dmux_drm_end(struct dmux_drm_guard *guard)
{
	struct dmux_drm_owner *o = guard->owner;

	if (!o)
		return;
	guard->owner = NULL;
	mutex_unlock(&o->dev[1]->master_mutex);
	mutex_unlock(&o->dev[0]->master_mutex);
	drm_dev_exit(guard->srcu[1]);
	drm_dev_exit(guard->srcu[0]);
	dmux_drm_owner_put(o);
}
EXPORT_SYMBOL_GPL(dmux_drm_end);
int dmux_drm_guard_epoch(struct dmux_drm_guard *guard, struct drm_device *dev,
                        u64 *epoch)
{
	struct dmux_drm_owner *o;
	int i;

	if (!guard || !guard->owner || !dev || !epoch)
		return -EINVAL;
	o = guard->owner;
	for (i = 0; i < 2; i++) {
		if (o->dev[i] == dev) {
			lockdep_assert_held(&dev->master_mutex);
			*epoch = o->epoch[i];
			return 0;
		}
	}
	return -ENOENT;
}
EXPORT_SYMBOL_GPL(dmux_drm_guard_epoch);
struct dmux_drm_owner *dmux_drm_owner_create(struct drm_device *a,
	struct file *fa, struct drm_device *b, struct file *fb)
{
	struct dmux_drm_owner *o;
	struct dmux_drm_guard guard = {};
	int i, ret;

	/* A stock kernel cannot detect drop/reacquire of the same master without
	 * driver-specific hooks. Do not silently substitute weaker authority.
	 */
	if (!IS_ENABLED(CONFIG_DRM_DMUX_AUTH_EPOCH))
		return ERR_PTR(-EOPNOTSUPP);
	if (!a || !b || a == b || !fa || !fb || fa == fb)
		return ERR_PTR(-EINVAL);
	/* Validate fops before dereferencing private_data from a supplied file.
	 * This API only accepts the registered driver's actual primary fops.
	 */
	if (!a->driver->fops || !b->driver->fops ||
	    fa->f_op != a->driver->fops || fb->f_op != b->driver->fops)
		return ERR_PTR(-EINVAL);
	o = kzalloc(sizeof(*o), GFP_KERNEL);
	if (!o)
		return ERR_PTR(-ENOMEM);
	/* Stable ordering independent of the requested handoff direction. */
	if ((unsigned long)a < (unsigned long)b) {
		o->dev[0] = a; o->file[0] = fa;
		o->dev[1] = b; o->file[1] = fb;
	} else {
		o->dev[0] = b; o->file[0] = fb;
		o->dev[1] = a; o->file[1] = fa;
	}
	kref_init(&o->ref);
	for (i = 0; i < 2; i++) {
		drm_dev_get(o->dev[i]);
		get_file(o->file[i]);
		o->priv[i] = o->file[i]->private_data;
	}
	for (i = 0; i < 2; i++) {
		struct drm_file *p = o->priv[i];
		if (!p || p->filp != o->file[i] || !p->minor ||
		    p->minor->dev != o->dev[i] || !drm_is_primary_client(p)) {
			ret = -EINVAL;
			goto fail;
		}
	}
	ret = dmux_drm_begin(o, &guard);
	if (ret)
		goto fail;
	for (i = 0; i < 2; i++) {
		o->master[i] = drm_master_get(o->priv[i]->master);
#ifdef CONFIG_DRM_DMUX_AUTH_EPOCH
		o->epoch[i] = o->dev[i]->master_epoch;
#endif
	}
	dmux_drm_end(&guard);
	return o;
fail:
	dmux_drm_owner_put(o);
	return ERR_PTR(ret);
}
EXPORT_SYMBOL_GPL(dmux_drm_owner_create);

struct dmux_drm_pins {
	struct dmux_drm_owner *owner;
	struct dmux_drm_endpoint endpoint[2];
	void *pin[2];
	bool module_held[2];
	struct drm_handoff_endpoint *registered[2];
	struct drm_atomic_commit *unresolved_commit;
	bool unresolved_switch;
};

void dmux_drm_pins_put(struct dmux_drm_pins *pins)
{
	int i;

	if (!pins)
		return;
	/* Release old plane states while driver lifetime and PM are pinned. */
	if (pins->unresolved_commit)
		drm_atomic_commit_put(pins->unresolved_commit);
	/* Endpoint cleanup may use the authority files and callback modules. */
	for (i = 1; i >= 0; i--) {
		struct dmux_drm_endpoint *e = &pins->endpoint[i];

		if (pins->pin[i])
			e->ops.put(e->data, pins->pin[i]);
		if (pins->module_held[i])
			module_put(e->ops.owner);
#if IS_ENABLED(CONFIG_DRM_DMUX_AUTH_EPOCH)
		drm_handoff_endpoint_put(pins->registered[i]);
#endif
	}
	dmux_drm_owner_put(pins->owner);
	kfree(pins);
}
EXPORT_SYMBOL_GPL(dmux_drm_pins_put);

int dmux_drm_pins_get(struct dmux_drm_owner *owner,
	const struct dmux_drm_endpoint endpoints[2], struct dmux_drm_pins **out)
{
	struct dmux_drm_guard guard = {};
	struct dmux_drm_pins *pins;
	struct file *files[2] = {};
	u64 epochs[2];
	int i, j, ret;

	if (!out)
		return -EINVAL;
	*out = NULL;
	if (!owner || !endpoints || !endpoints[0].dev ||
	    endpoints[0].dev == endpoints[1].dev)
		return -EINVAL;
	for (i = 0; i < 2; i++)
		if (!endpoints[i].dev || !endpoints[i].fb ||
		    endpoints[i].fb->dev != endpoints[i].dev ||
		    !endpoints[i].ops.get || !endpoints[i].ops.put)
			return -EINVAL;
	pins = kzalloc(sizeof(*pins), GFP_KERNEL);
	if (!pins)
		return -ENOMEM;
	pins->owner = owner;
	dmux_drm_owner_get(owner);
	for (i = 0; i < 2; i++)
		pins->endpoint[i] = endpoints[i];
	ret = dmux_drm_begin(owner, &guard);
	if (ret)
		goto fail;
	for (i = 0; i < 2; i++) {
		ret = dmux_drm_guard_epoch(&guard, endpoints[i].dev, &epochs[i]);
		if (ret)
			break;
		for (j = 0; j < 2; j++)
			if (owner->dev[j] == endpoints[i].dev)
				files[i] = owner->file[j];
	}
	dmux_drm_end(&guard);
	if (ret)
		goto fail;
	for (i = 0; i < 2; i++) {
		struct dmux_drm_endpoint *e = &pins->endpoint[i];

		if (!try_module_get(e->ops.owner)) {
			ret = -ENODEV;
			goto fail;
		}
		pins->module_held[i] = true;
	}
	for (i = 0; i < 2; i++) {
		struct dmux_drm_endpoint *e = &pins->endpoint[i];

		ret = e->ops.get(e->data, e->dev, files[i], epochs[i], e->fb,
				 &pins->pin[i]);
		if (ret)
			goto fail;
		if (!pins->pin[i]) {
			ret = -EPROTO;
			goto fail;
		}
	}
	/* A peer may lose master while the other endpoint resumes. */
	ret = dmux_drm_begin(owner, &guard);
	if (ret)
		goto fail;
	dmux_drm_end(&guard);
	*out = pins;
	return 0;
fail:
	dmux_drm_pins_put(pins);
	return ret;
}
EXPORT_SYMBOL_GPL(dmux_drm_pins_get);

#if IS_ENABLED(CONFIG_DRM_DMUX_AUTH_EPOCH)
static int registered_pin_get(void *data, struct drm_device *dev, struct file *file,
			      u64 epoch, struct drm_framebuffer *fb, void **out)
{
	return drm_handoff_endpoint_pin(data, file, epoch, fb, out);
}

static void registered_pin_put(void *data, void *pin)
{
	drm_handoff_endpoint_unpin(data, pin);
}
#endif

int dmux_drm_registered_pins_get(struct dmux_drm_owner *owner,
	struct drm_device *a, struct drm_framebuffer *fa,
	struct drm_device *b, struct drm_framebuffer *fb, struct dmux_drm_pins **out)
{
#if IS_ENABLED(CONFIG_DRM_DMUX_AUTH_EPOCH)
	struct drm_handoff_endpoint *ep[2];
	struct dmux_drm_pins *pins;
	struct dmux_drm_endpoint endpoints[2];
	int ret, i;
#endif
	if (!out)
		return -EINVAL;
	*out = NULL;
#if IS_ENABLED(CONFIG_DRM_DMUX_AUTH_EPOCH)
	if (!owner || !a || !b || a == b || !fa || !fb)
		return -EINVAL;
	ep[0] = drm_handoff_endpoint_lookup(a);
	if (IS_ERR(ep[0]))
		return PTR_ERR(ep[0]);
	ep[1] = drm_handoff_endpoint_lookup(b);
	if (IS_ERR(ep[1])) {
		ret = PTR_ERR(ep[1]);
		goto put_first;
	}
	for (i = 0; i < 2; i++) {
		endpoints[i] = (struct dmux_drm_endpoint) {
			.dev = i ? b : a, .fb = i ? fb : fa, .data = ep[i],
			.ops = { .owner = THIS_MODULE,
				.get = registered_pin_get, .put = registered_pin_put },
		};
	}
	ret = dmux_drm_pins_get(owner, endpoints, &pins);
	if (ret)
		goto put_second;
	if (!drm_handoff_endpoint_available(ep[0]) ||
	    !drm_handoff_endpoint_available(ep[1])) {
		dmux_drm_pins_put(pins);
		ret = -ENODEV;
		goto put_second;
	}
	pins->registered[0] = ep[0];
	pins->registered[1] = ep[1];
	*out = pins;
	return 0;
put_second:
	drm_handoff_endpoint_put(ep[1]);
put_first:
	drm_handoff_endpoint_put(ep[0]);
	return ret;
#else
	return -EOPNOTSUPP;
#endif
}
EXPORT_SYMBOL_GPL(dmux_drm_registered_pins_get);

static int dmux_prepare_source(struct dmux_drm_pins *pins,
	struct drm_connector *connector, struct drm_crtc *crtc,
	struct drm_modeset_acquire_ctx *ctx, struct drm_atomic_commit **out,
	bool planes_only, bool planes_drained)
{
	struct drm_atomic_commit *state;
	struct drm_connector_state *conn_state;
	struct drm_crtc_state *crtc_state;
	struct drm_plane_state *plane_state;
	struct drm_framebuffer *source_fb = NULL;
	struct drm_plane *plane;
	int i, ret;

	if (!out)
		return -EINVAL;
	*out = NULL;
	if (!pins || !connector || !crtc || !crtc->primary || !ctx ||
	    connector->dev != crtc->dev ||
	    connector->connector_type != DRM_MODE_CONNECTOR_eDP)
		return -EINVAL;
	for (i = 0; i < 2; i++)
		if (pins->endpoint[i].dev == crtc->dev)
			source_fb = pins->endpoint[i].fb;
	if (!source_fb)
		return -EINVAL;

	state = drm_atomic_commit_alloc(crtc->dev);
	if (!state)
		return -ENOMEM;
	state->acquire_ctx = ctx;
	state->allow_modeset = true;

	crtc_state = drm_atomic_get_crtc_state(state, crtc);
	if (IS_ERR(crtc_state)) {
		ret = PTR_ERR(crtc_state);
		goto fail;
	}
	conn_state = drm_atomic_get_connector_state(state, connector);
	if (IS_ERR(conn_state)) {
		ret = PTR_ERR(conn_state);
		goto fail;
	}
	plane_state = drm_atomic_get_plane_state(state, crtc->primary);
	if (IS_ERR(plane_state)) {
		ret = PTR_ERR(plane_state);
		goto fail;
	}
	if (!crtc_state->active || !crtc_state->enable || !crtc_state->mode_blob ||
	    conn_state->crtc != crtc ||
	    (!planes_drained && (plane_state->crtc != crtc || plane_state->fb != source_fb)) ||
	    (planes_drained && (crtc_state->plane_mask || plane_state->crtc || plane_state->fb))) {
		ret = -ESTALE;
		goto fail;
	}
	if (crtc_state->connector_mask != drm_connector_mask(connector)) {
		ret = -EBUSY;
		goto fail;
	}

	ret = drm_atomic_add_affected_planes(state, crtc);
	if (ret)
		goto fail;
	if (!planes_only) {
		ret = drm_atomic_set_crtc_for_connector(conn_state, NULL);
		if (ret)
			goto fail;
	}
	for_each_new_plane_in_state(state, plane, plane_state, i) {
		if (plane_state->crtc != crtc)
			continue;
		ret = drm_atomic_set_crtc_for_plane(plane_state, NULL);
		if (ret)
			goto fail;
		drm_atomic_set_fb_for_plane(plane_state, NULL);
	}
	if (!planes_only) {
		crtc_state->active = false;
		ret = drm_atomic_set_mode_prop_for_crtc(crtc_state, NULL);
		if (ret)
			goto fail;
	}
	*out = state;
	return 0;
fail:
	drm_atomic_commit_put(state);
	return ret;
}
int dmux_drm_prepare_source_disable(struct dmux_drm_pins *pins,
	struct drm_connector *connector, struct drm_crtc *crtc,
	struct drm_modeset_acquire_ctx *ctx, struct drm_atomic_commit **out)
{
	return dmux_prepare_source(pins, connector, crtc, ctx, out, false, false);
}
EXPORT_SYMBOL_GPL(dmux_drm_prepare_source_disable);

/* Construct a full-screen, unscaled primary scanout on an idle pipe. */
int dmux_drm_prepare_destination(struct dmux_drm_pins *pins,
	struct drm_connector *panel, struct drm_crtc *crtc,
	const struct drm_display_mode *mode, struct drm_modeset_acquire_ctx *ctx,
	struct drm_atomic_commit **out)
{
	struct drm_atomic_commit *state;
	struct drm_crtc_state *pipe;
	struct drm_plane_state *primary;
	struct drm_connector_state *connector;
	struct drm_framebuffer *fb;
	int i, ret;

	if (!out)
		return -EINVAL;
	*out = NULL;
	if (!pins || !panel || !crtc || !crtc->primary || !mode || !ctx ||
	    panel->dev != crtc->dev || panel->connector_type != DRM_MODE_CONNECTOR_eDP ||
	    !mode->hdisplay || !mode->vdisplay)
		return -EINVAL;
	if (pins->unresolved_commit || pins->unresolved_switch)
		return -ENOTRECOVERABLE;
	for (i = 0; i < 2; i++)
		if (pins->endpoint[i].dev == crtc->dev)
			break;
	if (i == 2)
		return -EINVAL;
	fb = pins->endpoint[i].fb;
	if (fb->width != mode->hdisplay || fb->height != mode->vdisplay)
		return -EINVAL;

	state = drm_atomic_commit_alloc(crtc->dev);
	if (!state)
		return -ENOMEM;
	state->acquire_ctx = ctx;
	state->allow_modeset = true;
	pipe = drm_atomic_get_crtc_state(state, crtc);
	if (IS_ERR(pipe)) {
		ret = PTR_ERR(pipe);
		goto fail;
	}
	connector = drm_atomic_get_connector_state(state, panel);
	if (IS_ERR(connector)) {
		ret = PTR_ERR(connector);
		goto fail;
	}
	primary = drm_atomic_get_plane_state(state, crtc->primary);
	if (IS_ERR(primary)) {
		ret = PTR_ERR(primary);
		goto fail;
	}
	if (pipe->enable || pipe->active || pipe->mode_blob || pipe->plane_mask ||
	    pipe->connector_mask || connector->crtc || primary->crtc || primary->fb) {
		ret = -EBUSY;
		goto fail;
	}
	ret = drm_atomic_set_mode_for_crtc(pipe, mode);
	if (ret)
		goto fail;
	pipe->active = true;
	ret = drm_atomic_set_crtc_for_connector(connector, crtc);
	if (ret)
		goto fail;
	ret = drm_atomic_set_crtc_for_plane(primary, crtc);
	if (ret)
		goto fail;
	drm_atomic_set_fb_for_plane(primary, fb);
	primary->src_x = primary->src_y = 0;
	primary->src_w = fb->width << 16;
	primary->src_h = fb->height << 16;
	primary->crtc_x = primary->crtc_y = 0;
	primary->crtc_w = fb->width;
	primary->crtc_h = fb->height;
	primary->rotation = DRM_MODE_ROTATE_0;
	*out = state;
	return 0;
fail:
	drm_atomic_commit_put(state);
	return ret;
}
EXPORT_SYMBOL_GPL(dmux_drm_prepare_destination);

struct drm_crtc_commit *dmux_drm_source_commit_get(struct drm_atomic_commit *state,
	struct drm_crtc *crtc)
{
	struct drm_crtc_commit *commit;
	unsigned int index;

	if (!state || !crtc || state->dev != crtc->dev)
		return ERR_PTR(-EINVAL);
	index = drm_crtc_index(crtc);
	if (index >= state->dev->mode_config.num_crtc || state->crtcs[index].ptr != crtc)
		return ERR_PTR(-EINVAL);
	commit = state->crtcs[index].commit;
	if (!commit || commit->crtc != crtc)
		return ERR_PTR(-ENODATA);
	return drm_crtc_commit_get(commit);
}
EXPORT_SYMBOL_GPL(dmux_drm_source_commit_get);

#if IS_ENABLED(CONFIG_DRM_DMUX_AUTH_EPOCH)
struct dmux_disable_admission {
	struct dmux_drm_pins *pins;
	struct dmux_drm_guard guard;
};

static int dmux_disable_enter(void *data)
{
	struct dmux_disable_admission *a = data;
	int ret;

	ret = dmux_drm_begin(a->pins->owner, &a->guard);
	if (ret)
		return ret;
	if (!drm_handoff_endpoint_available(a->pins->registered[0]) ||
	    !drm_handoff_endpoint_available(a->pins->registered[1])) {
		dmux_drm_end(&a->guard);
		return -ENODEV;
	}
	return 0;
}

static void dmux_disable_leave(void *data)
{
	struct dmux_disable_admission *a = data;

	dmux_drm_end(&a->guard);
}

static int dmux_submit_prepared(struct dmux_drm_pins *pins, int i,
	struct drm_atomic_commit *state, struct drm_crtc *crtc,
	const struct drm_handoff_admission *admission, struct drm_crtc_commit **out)
{
	struct drm_crtc_commit *commit;
	int ret;

	ret = drm_handoff_endpoint_commit(pins->registered[i], pins->pin[i], state, admission);
	if (!ret) {
		commit = dmux_drm_source_commit_get(state, crtc);
		if (IS_ERR(commit))
			ret = -ENOTRECOVERABLE;
		else
			*out = commit;
	}
	if (ret == -ENOTRECOVERABLE) {
		/* Keep both old and new state alive until hardware recovery. */
		pins->unresolved_commit = state;
		return ret;
	}
	drm_atomic_commit_put(state);
	return ret;
}

#endif

static int dmux_submit_source_disable(struct dmux_drm_pins *pins,
	struct drm_connector *connector, struct drm_crtc *crtc,
	struct drm_modeset_acquire_ctx *ctx, struct drm_crtc_commit **out,
	bool drain_planes)
{
#if IS_ENABLED(CONFIG_DRM_DMUX_AUTH_EPOCH)
	struct dmux_disable_admission a = { .pins = pins };
	const struct drm_handoff_admission admission = {
		.enter = dmux_disable_enter, .leave = dmux_disable_leave, .data = &a,
	};
	struct drm_atomic_commit *state;
	struct drm_crtc_commit *drained = NULL;
	unsigned long deadline;
	unsigned int retries = 0;
	int i, idx, ret;
#endif

	if (!out)
		return -EINVAL;
	*out = NULL;
#if IS_ENABLED(CONFIG_DRM_DMUX_AUTH_EPOCH)
	if (!pins || !crtc || !connector || !ctx)
		return -EINVAL;
	if (pins->unresolved_commit || pins->unresolved_switch)
		return -ENOTRECOVERABLE;
	for (i = 0; i < 2; i++)
		if (pins->endpoint[i].dev == crtc->dev)
			break;
	if (i == 2)
		return -EINVAL;
	if (!pins->registered[0] || !pins->registered[1])
		return -EOPNOTSUPP;

	if (drain_planes) {
		if (!drm_dev_enter(crtc->dev, &idx))
			return -ENODEV;
		ret = dmux_prepare_source(pins, connector, crtc, ctx, &state, true, false);
		drm_dev_exit(idx);
		if (!ret)
			ret = dmux_submit_prepared(pins, i, state, crtc, &admission, &drained);
		if (ret)
			return ret;
		/* The active head must deliver the detach flip before shutdown can
		 * unregister its NVKMS completion callback. Keep the CRTC locks and
		 * check the exact commit; a timeout is never drain evidence.
		 */
		if (!completion_done(&drained->flip_done) ||
		    !completion_done(&drained->hw_done) ||
		    !completion_done(&drained->cleanup_done) ||
		    crtc->state->commit != drained || !crtc->state->active ||
		    !crtc->state->enable || crtc->state->plane_mask ||
		    crtc->state->connector_mask != drm_connector_mask(connector)) {
			pr_err("dmux: source drain invalid flip=%d hw=%d cleanup=%d exact=%d active=%d enable=%d planes=%x connectors=%x expected=%x\n",
				completion_done(&drained->flip_done), completion_done(&drained->hw_done),
				completion_done(&drained->cleanup_done), crtc->state->commit == drained,
				crtc->state->active, crtc->state->enable, crtc->state->plane_mask,
				crtc->state->connector_mask, drm_connector_mask(connector));
			drm_crtc_commit_put(drained);
			return -ENOTRECOVERABLE;
		}
	}
	deadline = jiffies + msecs_to_jiffies(1000);
	for (;;) {
		if (!drm_dev_enter(crtc->dev, &idx)) {
			ret = -ENODEV;
			break;
		}
		ret = dmux_prepare_source(pins, connector, crtc, ctx, &state,
					  false, drain_planes);
		if (!ret && drained && crtc->state->commit != drained) {
			drm_atomic_commit_put(state);
			ret = -ESTALE;
		}
		drm_dev_exit(idx);
		if (!ret)
			ret = dmux_submit_prepared(pins, i, state, crtc, &admission, out);
		if (!drained || !time_before(jiffies, deadline))
			break;
		/* These errors are pre-publication. Release modeset locks so an
		 * event callback can finish, then revalidate the exact drain commit
		 * under fresh locks and fresh authority admission. Never drain twice.
		 */
		if (ret == -EDEADLK || ret == -EAGAIN || ret == -EBUSY) {
			if (!retries++)
				pr_info("dmux: retrying source head-disable admission: %d\n", ret);
		}
		if (ret == -EDEADLK) {
			ret = drm_modeset_backoff(ctx);
			if (ret)
				break;
		} else if (ret == -EAGAIN || ret == -EBUSY) {
			drm_modeset_drop_locks(ctx);
			usleep_range(1000, 2000);
		} else {
			break;
		}
	}
	if (drained) {
		drm_crtc_commit_put(drained);
		if (ret) {
			pr_err("dmux: source head-disable after drain failed: %d\n", ret);
			ret = -ENOTRECOVERABLE;
		} else if (retries) {
			pr_info("dmux: source head-disable recovered after %u retries\n", retries);
		}
	}
	return ret;
#else
	return -EOPNOTSUPP;
#endif
}
int dmux_drm_submit_source_disable(struct dmux_drm_pins *pins,
	struct drm_connector *connector, struct drm_crtc *crtc,
	struct drm_modeset_acquire_ctx *ctx, struct drm_crtc_commit **out)
{
	return dmux_submit_source_disable(pins, connector, crtc, ctx, out, false);
}
EXPORT_SYMBOL_GPL(dmux_drm_submit_source_disable);

int dmux_drm_submit_source_drain_disable(struct dmux_drm_pins *pins,
	struct drm_connector *connector, struct drm_crtc *crtc,
	struct drm_modeset_acquire_ctx *ctx, struct drm_crtc_commit **out)
{
	return dmux_submit_source_disable(pins, connector, crtc, ctx, out, true);
}
EXPORT_SYMBOL_GPL(dmux_drm_submit_source_drain_disable);

static int dmux_drm_check_disabled(struct drm_crtc *crtc,
	struct drm_crtc_commit *commit)
{
	const struct drm_crtc_state *state = crtc->state;

	if (!state || state->commit != commit)
		return -ESTALE;
	if (state->enable || state->active || state->plane_mask || state->connector_mask)
		return -EBUSY;
	return 0;
}

int dmux_drm_wait_crtc_disabled(struct dmux_drm_pins *pins,
	struct drm_crtc *crtc, struct drm_crtc_commit *commit,
	unsigned long timeout_jiffies)
{
	struct drm_device *dev;
	int idx, ret;

	if (!pins || !crtc || !commit || commit->crtc != crtc)
		return -EINVAL;
	dev = crtc->dev;
	if (pins->endpoint[0].dev != dev && pins->endpoint[1].dev != dev)
		return -EINVAL;

	/* The caller's reservation and commit ref cover the wait. No SRCU,
	 * master or modeset lock can hold teardown or cleanup behind us.
	 */
	if (!wait_for_completion_timeout(&commit->cleanup_done, timeout_jiffies))
		return -ETIMEDOUT;
	if (!completion_done(&commit->hw_done))
		return -EPROTO;
	if (!drm_dev_enter(dev, &idx))
		return -ENODEV;
	/* Observe one state without blocking teardown under unplug SRCU. */
	ret = -EAGAIN;
	if (!ww_mutex_trylock(&crtc->mutex.mutex, NULL))
		goto exit;

	ret = dmux_drm_check_disabled(crtc, commit);
	drm_modeset_unlock(&crtc->mutex);
exit:
	drm_dev_exit(idx);
	return ret;
}
EXPORT_SYMBOL_GPL(dmux_drm_wait_crtc_disabled);

int dmux_drm_source_begin(struct dmux_drm_pins *pins, struct drm_crtc *source,
	struct drm_crtc_commit *commit, struct dmux_drm_source_guard *guard)
{
#if IS_ENABLED(CONFIG_DRM_DMUX_AUTH_EPOCH)
	int ret;
#endif

	if (!guard)
		return -EINVAL;
	if (guard->source || guard->pair.owner)
		return -EBUSY;
	if (!pins || !source || !commit || commit->crtc != source ||
	    (pins->endpoint[0].dev != source->dev && pins->endpoint[1].dev != source->dev))
		return -EINVAL;
#if IS_ENABLED(CONFIG_DRM_DMUX_AUTH_EPOCH)
	if (pins->unresolved_commit)
		return -ENOTRECOVERABLE;
	if (!completion_done(&commit->cleanup_done))
		return -EAGAIN;
	if (!completion_done(&commit->hw_done))
		return -EPROTO;
	if (!pins->registered[0] || !pins->registered[1])
		return -EOPNOTSUPP;

	/* Match guarded atomic publication: modeset lock before master locks. */
	if (!ww_mutex_trylock(&source->mutex.mutex, NULL))
		return -EAGAIN;
	ret = dmux_drm_begin(pins->owner, &guard->pair);
	if (ret)
		goto unlock;
	if (!drm_handoff_endpoint_available(pins->registered[0]) ||
	    !drm_handoff_endpoint_available(pins->registered[1]))
		ret = -ENODEV;
	else
		ret = dmux_drm_check_disabled(source, commit);
	if (!ret) {
		guard->source = source;
		return 0;
	}
	dmux_drm_end(&guard->pair);
unlock:
	drm_modeset_unlock(&source->mutex);
	return ret;
#else
	return -EOPNOTSUPP;
#endif
}
EXPORT_SYMBOL_GPL(dmux_drm_source_begin);

void dmux_drm_source_end(struct dmux_drm_source_guard *guard)
{
	struct drm_crtc *source = guard->source;

	if (!source)
		return;
	guard->source = NULL;
	dmux_drm_end(&guard->pair);
	drm_modeset_unlock(&source->mutex);
}
EXPORT_SYMBOL_GPL(dmux_drm_source_end);

#if IS_ENABLED(CONFIG_DRM_DMUX_AUTH_EPOCH)
/* Both callers already validated the exact completed source disable. */
static int dmux_check_source_psr(const struct drm_crtc_commit *commit,
				const struct drm_connector *nv_panel)
{
	int status;

	if (commit->crtc->dev == nv_panel->dev)
		return 0;
	status = commit->handoff_psr_exit;
	if (status == 1)
		return 0;
	return status < 0 ? status : -ENODATA;
}
#endif

#if IS_ENABLED(CONFIG_DRM_DMUX_AUTH_EPOCH)
static int dmux_read_panel_pair(struct dmux_drm_pins *pins, int nv,
	const struct dmux_drm_panel_route *route, bool *discrete)
{
	struct drm_handoff_panel_state state;
	int ret;

	if (!route->acpi_id)
		return -EINVAL;
	ret = drm_handoff_endpoint_read_identity(pins->registered[nv], pins->pin[nv],
		route->nv_panel, route->display, &state);
	if (ret)
		return ret;
	if (state.acpi_id != route->acpi_id)
		return -ESTALE;
	*discrete = state.discrete;
	return 0;
}
#endif

enum dmux_mux_command { DMUX_FW_SWITCH, DMUX_FW_PRE, DMUX_FW_POST };

static int dmux_mux_dispatch(struct dmux_drm_pins *pins, struct drm_crtc *source,
	struct drm_crtc_commit *commit, struct dmux_drm_panel_route *route,
	struct drm_crtc *destination, enum dmux_mux_command command, u32 *rm_status)
{
#if IS_ENABLED(CONFIG_DRM_DMUX_AUTH_EPOCH) && IS_REACHABLE(CONFIG_DRM_DISPLAY_HELPER) && IS_ENABLED(CONFIG_DRM_DISPLAY_DP_HELPER)
	struct dmux_drm_source_guard guard = {};
	struct drm_modeset_lock *connection;
	struct drm_connector *nv_panel;
	bool discrete, target_discrete;
	int i, ret;
#endif

	if (!rm_status)
		return -EINVAL;
	*rm_status = 0;
#if IS_ENABLED(CONFIG_DRM_DMUX_AUTH_EPOCH) && IS_REACHABLE(CONFIG_DRM_DISPLAY_HELPER) && IS_ENABLED(CONFIG_DRM_DISPLAY_DP_HELPER)
	if (!pins || !source || !route || !route->nv_panel || !route->intel_panel)
		return -EINVAL;
	nv_panel = route->nv_panel;
	for (i = 0; i < 2; i++)
		if (pins->endpoint[i].dev == nv_panel->dev)
			break;
	if (i == 2 || route->intel_panel->dev != pins->endpoint[1 - i].dev ||
	    (destination && (source->dev == destination->dev ||
	    (destination->dev != nv_panel->dev && destination->dev != route->intel_panel->dev))))
		return -EINVAL;
	/* Freeze NVIDIA connector routing and exclude its modeset-lock-all
	 * subownership ioctls before checking the current source.
	 */
	connection = &nv_panel->dev->mode_config.connection_mutex;
	if (!ww_mutex_trylock(&connection->mutex, NULL))
		return -EAGAIN;
	if (destination && !ww_mutex_trylock(&destination->mutex.mutex, NULL)) {
		ret = -EAGAIN;
		goto unlock;
	}
	ret = dmux_drm_source_begin(pins, source, commit, &guard);
	if (ret)
		goto unlock_destination;
	if (pins->unresolved_switch || route->uncertain)
		ret = -ENOTRECOVERABLE;
	else
		ret = dmux_check_source_psr(commit, nv_panel);
	if (!ret && destination &&
	    (!destination->state || destination->state->active ||
	     destination->state->enable || destination->state->connector_mask ||
	     destination->state->plane_mask))
		ret = -EBUSY;
	if (!ret)
		ret = dmux_read_panel_pair(pins, i, route, &discrete);
	target_discrete = source->dev != nv_panel->dev;
	if (!ret && command != DMUX_FW_SWITCH &&
	    discrete != (command == DMUX_FW_POST ? target_discrete : !target_discrete))
		ret = -ESTALE;
	if (!ret && command == DMUX_FW_POST && !route->intel_aux_held)
		ret = -EBUSY;
	if (!ret && !route->intel_aux_held) {
		ret = drm_dp_aux_handoff_hold(route->intel_panel, route);
		if (!ret)
			route->intel_aux_held = true;
	}
	if (!ret) {
		if (command == DMUX_FW_SWITCH)
			ret = drm_handoff_endpoint_switch(pins->registered[i], pins->pin[i],
				nv_panel, route->display, target_discrete, rm_status);
		else
			ret = drm_handoff_endpoint_run_phase(pins->registered[i], pins->pin[i],
				nv_panel, route->display, target_discrete, command == DMUX_FW_POST,
				rm_status);
		if (ret == -ENOTRECOVERABLE) {
			pins->unresolved_switch = true;
			route->uncertain = true;
		}
	}
	dmux_drm_source_end(&guard);
unlock_destination:
	if (destination)
		drm_modeset_unlock(&destination->mutex);
unlock:
	drm_modeset_unlock(connection);
	return ret;
#else
	return -EOPNOTSUPP;
#endif
}
int dmux_drm_submit_mux_switch(struct dmux_drm_pins *pins, struct drm_crtc *source,
	struct drm_crtc_commit *commit, struct dmux_drm_panel_route *route, u32 *rm_status)
{
	return dmux_mux_dispatch(pins, source, commit, route, NULL, DMUX_FW_SWITCH, rm_status);
}
EXPORT_SYMBOL_GPL(dmux_drm_submit_mux_switch);

/*
 * -EAGAIN with no RM status is a pre-submission refusal. Wait for admission
 * after source wake/hotplug without ever retrying a submitted firmware call.
 * dmux_mux_dispatch drops all modeset/master/private locks before returning.
 */
int dmux_drm_wait_mux_switch_admission(struct dmux_drm_pins *pins,
    struct drm_crtc *source, struct drm_crtc_commit *commit,
    struct dmux_drm_panel_route *route, u32 *rm_status, unsigned int timeout_ms)
{
    unsigned long deadline;
    unsigned int attempts = 0;
    int ret;

    if (!rm_status || !timeout_ms)
        return -EINVAL;
    deadline = jiffies + msecs_to_jiffies(timeout_ms);
    for (;;) {
        attempts++;
        ret = dmux_drm_submit_mux_switch(pins, source, commit, route, rm_status);
        if (ret != -EAGAIN || *rm_status) {
            if (attempts > 1)
                pr_info("dmux switch admission attempts=%u result=%d rm_status=0x%x\n",
                        attempts, ret, *rm_status);
            return ret;
        }
        if (time_after_eq(jiffies, deadline)) {
            pr_info("dmux switch admission expired attempts=%u rm_status=0x%x\n",
                    attempts, *rm_status);
            return -ETIMEDOUT;
        }
        schedule_timeout_uninterruptible(min_t(unsigned long,
            msecs_to_jiffies(20), deadline - jiffies));
    }
}
EXPORT_SYMBOL_GPL(dmux_drm_wait_mux_switch_admission);

int dmux_drm_run_mux_phase(struct dmux_drm_pins *pins, struct drm_crtc *source,
	struct drm_crtc_commit *commit, struct dmux_drm_panel_route *route, struct drm_crtc *destination, bool post,
	u32 *rm_status)
{
	if (!destination)
		return -EINVAL;
	return dmux_mux_dispatch(pins, source, commit, route, destination,
				 post ? DMUX_FW_POST : DMUX_FW_PRE, rm_status);
}
EXPORT_SYMBOL_GPL(dmux_drm_run_mux_phase);

/* PRE/POST can encounter the same transient read/master/connector/driver
 * admission contention as SWITCH. EAGAIN with no RM status is exclusively a
 * not-submitted refusal in the endpoint protocol. Never replay an accepted or
 * uncertain firmware operation. Dispatch releases every lock before return.
 */
int dmux_drm_wait_mux_phase_admission(struct dmux_drm_pins *pins,
	struct drm_crtc *source, struct drm_crtc_commit *commit,
	struct dmux_drm_panel_route *route, struct drm_crtc *destination, bool post,
	u32 *rm_status, unsigned int timeout_ms)
{
	unsigned long deadline, now;
	unsigned int attempts = 0;
	int ret;

	if (!rm_status || !timeout_ms || !destination)
		return -EINVAL;
	deadline = jiffies + msecs_to_jiffies(timeout_ms);
	for (;;) {
		attempts++;
		ret = dmux_drm_run_mux_phase(pins, source, commit, route,
					      destination, post, rm_status);
		if (ret != -EAGAIN || *rm_status) {
			if (attempts > 1)
				pr_info("dmux %s admission attempts=%u result=%d rm_status=0x%x\n",
					post ? "post" : "pre", attempts, ret, *rm_status);
			return ret;
		}
		now = jiffies;
		if (time_after_eq(now, deadline)) {
			pr_info("dmux %s admission expired attempts=%u rm_status=0x%x\n",
				post ? "post" : "pre", attempts, *rm_status);
			return -ETIMEDOUT;
		}
		schedule_timeout_uninterruptible(min_t(unsigned long,
			msecs_to_jiffies(20), deadline - now));
	}
}
EXPORT_SYMBOL_GPL(dmux_drm_wait_mux_phase_admission);

static int dmux_query_route(struct dmux_drm_pins *pins, struct drm_connector *panel,
	u32 display, bool *discrete, struct dmux_drm_panel_route *route, bool reopen)
{
#if IS_ENABLED(CONFIG_DRM_DMUX_AUTH_EPOCH)
	struct dmux_drm_guard guard = {};
	struct drm_modeset_lock *connection;
	int i, ret;
#endif

	if (!pins || !panel || !discrete)
		return -EINVAL;
#if IS_ENABLED(CONFIG_DRM_DMUX_AUTH_EPOCH)
	for (i = 0; i < 2; i++)
		if (pins->endpoint[i].dev == panel->dev)
			break;
	if (i == 2)
		return -EINVAL;
	if (!pins->registered[0] || !pins->registered[1])
		return -EOPNOTSUPP;
	if (route && (!route->intel_panel || route->intel_panel->dev != pins->endpoint[1 - i].dev))
		return -EINVAL;
	if (pins->unresolved_switch || pins->unresolved_commit || (route && route->uncertain))
		return -ENOTRECOVERABLE;
	connection = &panel->dev->mode_config.connection_mutex;
	if (!ww_mutex_trylock(&connection->mutex, NULL))
		return -EAGAIN;
	ret = dmux_drm_begin(pins->owner, &guard);
	if (!ret) {
		if (!drm_handoff_endpoint_available(pins->registered[0]) ||
		    !drm_handoff_endpoint_available(pins->registered[1]))
			ret = -ENODEV;
		else if (route)
			ret = dmux_read_panel_pair(pins, i, route, discrete);
		else
			ret = drm_handoff_endpoint_read_route(pins->registered[i], pins->pin[i],
				panel, display, discrete);
		if (!ret && reopen) {
#if IS_REACHABLE(CONFIG_DRM_DISPLAY_HELPER) && IS_ENABLED(CONFIG_DRM_DISPLAY_DP_HELPER)
			if (*discrete)
				ret = -ESTALE;
			else if (route->intel_aux_held) {
				ret = drm_dp_aux_handoff_try_release(route->intel_panel, route);
				if (!ret)
					route->intel_aux_held = false;
			}
#else
			ret = -EOPNOTSUPP;
#endif
		}
		dmux_drm_end(&guard);
	}
	drm_modeset_unlock(connection);
	return ret;
#else
	return -EOPNOTSUPP;
#endif
}
int dmux_drm_validate_panel_route(struct dmux_drm_pins *pins,
	struct dmux_drm_panel_route *route, bool *discrete)
{
	if (!route)
		return -EINVAL;
	return dmux_query_route(pins, route->nv_panel, route->display, discrete, route, false);
}
EXPORT_SYMBOL_GPL(dmux_drm_validate_panel_route);

int dmux_drm_wait_panel_route(struct dmux_drm_pins *pins,
	struct dmux_drm_panel_route *route, bool *discrete, unsigned int timeout_ms)
{
	unsigned long deadline, now;
	bool observed;
	int ret;

	if (!discrete || !timeout_ms)
		return -EINVAL;
	deadline = jiffies + msecs_to_jiffies(timeout_ms);
	for (;;) {
		ret = dmux_drm_validate_panel_route(pins, route, &observed);
		if (!ret) {
			*discrete = observed;
			return 0;
		}
		if (ret != -EAGAIN)
			return ret;
		now = jiffies;
		if (time_after_eq(now, deadline))
			return -ETIMEDOUT;
		/* A hotplug/connector probe can overlap the just-completed enable.
		 * Never retry SWITCH/PRE/POST here or infer a route from a busy read.
		 * The one-shot reader has released modeset, master and driver locks.
		 */
		schedule_timeout_uninterruptible(min_t(unsigned long,
			msecs_to_jiffies(20), deadline - now));
	}
}
EXPORT_SYMBOL_GPL(dmux_drm_wait_panel_route);

int dmux_drm_reopen_intel_aux(struct dmux_drm_pins *pins, struct dmux_drm_panel_route *route)
{
	bool discrete;

	if (!route)
		return -EINVAL;
	return dmux_query_route(pins, route->nv_panel, route->display, &discrete, route, true);
}
EXPORT_SYMBOL_GPL(dmux_drm_reopen_intel_aux);

int dmux_drm_read_mux_route(struct dmux_drm_pins *pins, struct drm_connector *panel,
	u32 display, bool *discrete)
{
	return dmux_query_route(pins, panel, display, discrete, NULL, false);
}
EXPORT_SYMBOL_GPL(dmux_drm_read_mux_route);

#if IS_ENABLED(CONFIG_DRM_DMUX_AUTH_EPOCH)
struct dmux_destination_admission {
	struct dmux_disable_admission pair;
	const struct dmux_drm_destination *dest;
	int nv;
};

static int dmux_destination_enter(void *data)
{
	struct dmux_destination_admission *a = data;
	const struct dmux_drm_destination *d = a->dest;
	struct dmux_drm_pins *pins = a->pair.pins;
	bool discrete;
	int ret;

	ret = dmux_disable_enter(&a->pair);
	if (ret)
		return ret;
	ret = dmux_drm_check_disabled(d->source, d->disabled);
	if (!ret)
		ret = dmux_check_source_psr(d->disabled, d->route->nv_panel);
	if (!ret && d->route->intel_aux_held != (d->panel == d->route->nv_panel))
		ret = -EBUSY;
	if (!ret)
		ret = dmux_read_panel_pair(pins, a->nv, d->route, &discrete);
	if (!ret && discrete != (d->crtc->dev == d->route->nv_panel->dev))
		ret = -ESTALE;
	if (ret)
		dmux_disable_leave(&a->pair);
	return ret;
}

static void dmux_destination_leave(void *data)
{
	struct dmux_destination_admission *a = data;

	dmux_disable_leave(&a->pair);
}
#endif

int dmux_drm_submit_destination(struct dmux_drm_pins *pins,
	const struct dmux_drm_destination *d, struct drm_modeset_acquire_ctx *ctx,
	struct drm_crtc_commit **out)
{
#if IS_ENABLED(CONFIG_DRM_DMUX_AUTH_EPOCH)
	struct dmux_destination_admission a = { .pair.pins = pins, .dest = d };
	struct drm_handoff_admission admission = {
		.enter = dmux_destination_enter, .leave = dmux_destination_leave, .data = &a,
	};
	struct drm_atomic_commit *state;
	int dst, idx, ret;
#endif

	if (!out)
		return -EINVAL;
	*out = NULL;
#if IS_ENABLED(CONFIG_DRM_DMUX_AUTH_EPOCH)
	if (!pins || !ctx || !d || !d->source || !d->disabled || !d->route ||
	    !d->route->intel_panel || !d->route->nv_panel ||
	    !d->panel || !d->crtc || !d->mode || d->disabled->crtc != d->source ||
	    d->panel->dev != d->crtc->dev || d->source->dev == d->crtc->dev ||
	    (d->panel != d->route->intel_panel && d->panel != d->route->nv_panel))
		return -EINVAL;
	dst = pins->endpoint[0].dev == d->crtc->dev ? 0 : 1;
	a.nv = pins->endpoint[0].dev == d->route->nv_panel->dev ? 0 : 1;
	if (pins->endpoint[dst].dev != d->crtc->dev ||
	    pins->endpoint[1 - dst].dev != d->source->dev ||
	    pins->endpoint[a.nv].dev != d->route->nv_panel->dev ||
	    pins->endpoint[1 - a.nv].dev != d->route->intel_panel->dev)
		return -EINVAL;
	if (d->route->uncertain || pins->unresolved_commit || pins->unresolved_switch)
		return -ENOTRECOVERABLE;
	if (!pins->registered[0] || !pins->registered[1])
		return -EOPNOTSUPP;
	if (!completion_done(&d->disabled->cleanup_done))
		return -EAGAIN;
	if (!completion_done(&d->disabled->hw_done))
		return -EPROTO;

	/* Use the destination's acquire context across both DRM devices.
	 * These locks span driver checking, publication and synchronous return.
	 */
	ret = drm_modeset_lock(&d->source->mutex, ctx);
	if (ret)
		return ret;
	ret = drm_modeset_lock(&d->route->nv_panel->dev->mode_config.connection_mutex, ctx);
	if (ret)
		return ret;
	ret = dmux_destination_enter(&a);
	if (ret)
		return ret;
	dmux_destination_leave(&a);
	if (!drm_dev_enter(d->crtc->dev, &idx))
		return -ENODEV;
	ret = dmux_drm_prepare_destination(pins, d->panel, d->crtc, d->mode, ctx, &state);
	if (!ret) {
		ret = dmux_submit_prepared(pins, dst, state, d->crtc, &admission, out);
		if (ret == -ENOTRECOVERABLE)
			d->route->uncertain = true;
	}
	drm_dev_exit(idx);
	return ret;
#else
	return -EOPNOTSUPP;
#endif
}
EXPORT_SYMBOL_GPL(dmux_drm_submit_destination);

int dmux_drm_restore_source(struct dmux_drm_pins *pins,
	const struct dmux_drm_destination *d, struct drm_modeset_acquire_ctx *ctx,
	struct drm_crtc_commit **out)
{
#if IS_ENABLED(CONFIG_DRM_DMUX_AUTH_EPOCH)
	struct dmux_destination_admission a = { .pair.pins = pins, .dest = d };
	const struct drm_handoff_admission admission = {
		.enter = dmux_destination_enter, .leave = dmux_destination_leave, .data = &a,
	};
	struct drm_atomic_commit *state;
	int dst, idx, ret;
#endif

	if (!out)
		return -EINVAL;
	*out = NULL;
#if IS_ENABLED(CONFIG_DRM_DMUX_AUTH_EPOCH)
	if (!pins || !d || !d->route || !d->route->intel_panel || !d->route->nv_panel ||
	    !d->panel || !d->crtc || !d->mode || !d->disabled || !ctx ||
	    d->source != d->crtc || d->disabled->crtc != d->crtc ||
	    d->panel->dev != d->crtc->dev ||
	    (d->panel != d->route->intel_panel && d->panel != d->route->nv_panel))
		return -EINVAL;
	dst = pins->endpoint[0].dev == d->crtc->dev ? 0 : 1;
	a.nv = pins->endpoint[0].dev == d->route->nv_panel->dev ? 0 : 1;
	if (pins->endpoint[dst].dev != d->crtc->dev ||
	    pins->endpoint[a.nv].dev != d->route->nv_panel->dev ||
	    pins->endpoint[1 - a.nv].dev != d->route->intel_panel->dev)
		return -EINVAL;
	if (pins->unresolved_commit || pins->unresolved_switch || d->route->uncertain)
		return -ENOTRECOVERABLE;
	if (!pins->registered[0] || !pins->registered[1])
		return -EOPNOTSUPP;
	if (!completion_done(&d->disabled->cleanup_done) ||
	    !completion_done(&d->disabled->hw_done))
		return -EAGAIN;
	ret = drm_modeset_lock(&d->crtc->mutex, ctx);
	if (ret)
		return ret;
	ret = drm_modeset_lock(&d->route->nv_panel->dev->mode_config.connection_mutex, ctx);
	if (ret)
		return ret;
	ret = dmux_destination_enter(&a);
	if (ret)
		return ret;
	dmux_destination_leave(&a);
	if (!drm_dev_enter(d->crtc->dev, &idx))
		return -ENODEV;
	ret = dmux_drm_prepare_destination(pins, d->panel, d->crtc, d->mode, ctx, &state);
	if (!ret) {
		ret = dmux_submit_prepared(pins, dst, state, d->crtc, &admission, out);
		if (ret == -ENOTRECOVERABLE)
			d->route->uncertain = true;
	}
	drm_dev_exit(idx);
	return ret;
#else
	return -EOPNOTSUPP;
#endif
}
EXPORT_SYMBOL_GPL(dmux_drm_restore_source);

int dmux_drm_enable_destination(struct dmux_drm_pins *pins,
	const struct dmux_drm_destination *dest, const struct dmux_ticket *ticket,
	unsigned int timeout_ms, struct drm_crtc_commit **out)
{
	unsigned long deadline, remaining, now;
	bool link_pending = false;
	struct dmux_snapshot snapshot;
	struct drm_modeset_acquire_ctx ctx;
	int ret;

	if (!out)
		return -EINVAL;
	*out = NULL;
	if (!pins || !dest || !ticket || !ticket->tx || !timeout_ms)
		return -EINVAL;
	deadline = jiffies + msecs_to_jiffies(timeout_ms);

	for (;;) {
		dmux_snapshot(ticket->tx, &snapshot);
		if (snapshot.invalidated || snapshot.done ||
		    snapshot.stage != DMUX_ENABLE ||
		    snapshot.transaction != ticket->transaction ||
		    snapshot.operation != ticket->operation ||
		    snapshot.generation != ticket->generation) {
			ret = -ESTALE;
			break;
		}

		drm_modeset_acquire_init(&ctx, 0);
		ret = dmux_drm_submit_destination(pins, dest, &ctx, out);
		if (ret == -EDEADLK) {
			/* NVIDIA may have admitted link work before atomic check
			 * encountered the wound/wait conflict.
			 */
			if (dest->route && dest->panel == dest->route->nv_panel)
				link_pending = true;
			ret = drm_modeset_backoff(&ctx) ?: -EAGAIN;
		}
		drm_modeset_drop_locks(&ctx);
		drm_modeset_acquire_fini(&ctx);
		if (ret == -EINPROGRESS)
			link_pending = true;
		else if (ret != -EDEADLK && ret != -EAGAIN && ret != -EBUSY)
			break;

		if (time_after_eq(jiffies, deadline)) {
			ret = -ETIMEDOUT;
			break;
		}
		schedule_timeout_uninterruptible(msecs_to_jiffies(20));
	}

	if (!ret) {
		now = jiffies;
		remaining = time_before(now, deadline) ? deadline - now : 0;
		/* This proves DRM bookkeeping is drained, independent of PRESENT. */
		if (!wait_for_completion_timeout(&(*out)->cleanup_done, remaining) ||
		    !completion_done(&(*out)->hw_done))
			ret = -ENOTRECOVERABLE;
	}
	if (ret && (link_pending || ret == -ENOTRECOVERABLE)) {
		/* A timeout or invalidation does not stop already admitted work. */
		dest->route->uncertain = true;
		return -ENOTRECOVERABLE;
	}
	return ret;
}
EXPORT_SYMBOL_GPL(dmux_drm_enable_destination);

static int observe_scanout(struct dmux_drm_pins *pins, struct drm_connector *panel,
	struct drm_crtc *crtc, struct drm_crtc_commit *enabled, bool start, u64 *sequence)
{
	struct dmux_drm_guard guard = {};
	struct drm_modeset_lock *connection = &crtc->dev->mode_config.connection_mutex;
	struct drm_plane *primary = crtc->primary;
	struct drm_framebuffer *fb;
	int endpoint = pins->endpoint[0].dev == crtc->dev ? 0 : 1;
	int ret = -EAGAIN;

	if (pins->endpoint[endpoint].dev != crtc->dev)
		return -EINVAL;
	fb = pins->endpoint[endpoint].fb;

	if (!ww_mutex_trylock(&connection->mutex, NULL))
		return -EAGAIN;
	if (!ww_mutex_trylock(&crtc->mutex.mutex, NULL))
		goto unlock_connection;
	if (!ww_mutex_trylock(&primary->mutex.mutex, NULL))
		goto unlock_crtc;
	ret = dmux_drm_begin(pins->owner, &guard);
	if (ret)
		goto unlock_primary;
	if (!crtc->state || crtc->state->commit != enabled ||
	    !crtc->state->active || !crtc->state->enable ||
	    crtc->state->connector_mask != drm_connector_mask(panel) ||
	    !panel->state || panel->state->crtc != crtc ||
	    !primary->state || primary->state->crtc != crtc || primary->state->fb != fb) {
		ret = -ESTALE;
		goto end;
	}
	if (!drm_dev_has_vblank(crtc->dev) || crtc->state->no_vblank) {
		ret = -EOPNOTSUPP;
		goto end;
	}
	if (start) {
		ret = drm_crtc_vblank_get(crtc);
		if (!ret)
			*sequence = drm_crtc_vblank_count(crtc);
	}
end:
	dmux_drm_end(&guard);
unlock_primary:
	drm_modeset_unlock(&primary->mutex);
unlock_crtc:
	drm_modeset_unlock(&crtc->mutex);
unlock_connection:
	drm_modeset_unlock(connection);
	return ret;
}

int dmux_drm_wait_scanout(struct dmux_drm_pins *pins, struct drm_connector *panel,
	struct drm_crtc *crtc, struct drm_crtc_commit *enabled, unsigned long timeout)
{
	unsigned long deadline = jiffies + timeout, now, remaining;
	u64 sequence;
	int ret;

	if (!pins || !panel || !crtc || !enabled || !crtc->primary ||
	    enabled->crtc != crtc || panel->dev != crtc->dev ||
	    panel->connector_type != DRM_MODE_CONNECTOR_eDP)
		return -EINVAL;
	if (!timeout)
		return -EINVAL;
	/* Every observation drops its locks. A hotplug probe or another reader
	 * must not turn a transient trylock failure into firmware rollback.
	 * One deadline covers commit drain, admission, vblank and revalidation.
	 */
	if (!wait_for_completion_timeout(&enabled->hw_done, timeout))
		return -ETIMEDOUT;
	now = jiffies;
	remaining = time_before(now, deadline) ? deadline - now : 0;
	if (!wait_for_completion_timeout(&enabled->cleanup_done, remaining))
		return -ETIMEDOUT;
	for (;;) {
		ret = observe_scanout(pins, panel, crtc, enabled, true, &sequence);
		if (ret != -EAGAIN)
			break;
		now = jiffies;
		if (time_after_eq(now, deadline))
			return -ETIMEDOUT;
		schedule_timeout_uninterruptible(min_t(unsigned long,
			msecs_to_jiffies(20), deadline - now));
	}
	if (ret)
		return ret;
	now = jiffies;
	remaining = time_before(now, deadline) ? deadline - now : 0;
	if (wait_event_timeout(*drm_crtc_vblank_waitqueue(crtc),
			       drm_crtc_vblank_count(crtc) != sequence, remaining)) {
		for (;;) {
			ret = observe_scanout(pins, panel, crtc, enabled, false, &sequence);
			if (ret != -EAGAIN)
				break;
			now = jiffies;
			if (time_after_eq(now, deadline)) {
				ret = -ETIMEDOUT;
				break;
			}
			schedule_timeout_uninterruptible(min_t(unsigned long,
				msecs_to_jiffies(20), deadline - now));
		}
	} else {
		ret = -ETIMEDOUT;
	}
	drm_crtc_vblank_put(crtc);
	return ret;
}
EXPORT_SYMBOL_GPL(dmux_drm_wait_scanout);
