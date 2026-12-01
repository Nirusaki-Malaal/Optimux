// SPDX-License-Identifier: GPL-2.0-only
#include <linux/err.h>
#include <linux/jiffies.h>
#include <linux/ktime.h>
#include <linux/kref.h>
#include <linux/mutex.h>
#include <linux/slab.h>
#include <drm/drm_atomic.h>
#include <drm/display/drm_dp_helper.h>
#include <drm/drm_connector.h>
#include <drm/drm_crtc.h>
#include <drm/drm_framebuffer.h>
#include "dmux_phn16_provider.h"

#define PHN16_DRAIN_MS 3000

static DEFINE_MUTEX(provider_lock);
static bool provider_registered;

struct dmux_phn16_provider {
	struct kref ref;
	struct dmux_group *group;
	struct dmux_drm_owner *owner;
	struct dmux_drm_panel_route route;
	struct dmux_phn16_hooks hooks;
	void *data;
};

struct phn16_request {
	struct kref ref;
	struct dmux_phn16_scanout scanout[2];
	struct drm_display_mode modes[2];
};

struct phn16_transaction {
	struct dmux_drm_pins *pins;
	struct drm_crtc_commit *disabled;
	struct drm_crtc_commit *enabled;
	bool firmware_prepared;
};

static void provider_free(struct kref *ref)
{
	struct dmux_phn16_provider *p = container_of(ref, struct dmux_phn16_provider, ref);

	drm_connector_put(p->route.nv_panel);
	drm_connector_put(p->route.intel_panel);
	dmux_drm_owner_put(p->owner);
	p->hooks.put(p->data);
	module_put(p->hooks.owner);
	mutex_lock(&provider_lock);
	provider_registered = false;
	mutex_unlock(&provider_lock);
	kfree(p);
}

static void provider_get(void *data)
{
	struct dmux_phn16_provider *p = data;

	kref_get(&p->ref);
}

static void provider_put(void *data)
{
	struct dmux_phn16_provider *p = data;

	kref_put(&p->ref, provider_free);
}

static void request_free(struct kref *ref)
{
	struct phn16_request *r = container_of(ref, struct phn16_request, ref);

	drm_framebuffer_put(r->scanout[1].fb);
	drm_framebuffer_put(r->scanout[0].fb);
	kfree(r);
}

static void request_get(void *data, const struct dmux_request *request)
{
	struct phn16_request *r = request->owner;

	kref_get(&r->ref);
}

static void request_put(void *data, const struct dmux_request *request)
{
	struct phn16_request *r = request->owner;

	kref_put(&r->ref, request_free);
}

static int validate(void *data, const struct dmux_request *request, enum dmux_route target)
{
	struct dmux_phn16_provider *p = data;
	struct dmux_drm_guard guard = {};
	int ret = dmux_drm_begin(p->owner, &guard);

	if (ret)
		return ret;
	dmux_drm_end(&guard);
	return p->hooks.validate(p->data, target);
}

static int get_pins(struct dmux_phn16_provider *p,
	const struct dmux_phn16_scanout scanout[2], struct dmux_drm_pins **out)
{
	return dmux_drm_registered_pins_get(p->owner, p->route.intel_panel->dev,
		scanout[0].fb, p->route.nv_panel->dev, scanout[1].fb, out);
}

static int pin(void *data, const struct dmux_request *request, void **out)
{
	struct phn16_request *r = request->owner;
	struct phn16_transaction *t;
	int ret;

	t = kzalloc_obj(*t);
	if (!t)
		return -ENOMEM;
	ret = get_pins(data, r->scanout, &t->pins);
	if (ret) {
		kfree(t);
		return ret;
	}
	*out = t;
	return 0;
}

static void unpin(void *data, void *pins)
{
	struct phn16_transaction *t = pins;

	if (t->enabled)
		drm_crtc_commit_put(t->enabled);
	if (t->disabled)
		drm_crtc_commit_put(t->disabled);
	dmux_drm_pins_put(t->pins);
	kfree(t);
}

static int quiesce(struct phn16_transaction *t, struct drm_connector *panel,
	struct drm_crtc *crtc, bool drain_planes)
{
	struct drm_modeset_acquire_ctx ctx;
	int ret;

	if (t->disabled) {
		drm_crtc_commit_put(t->disabled);
		t->disabled = NULL;
	}
	drm_modeset_acquire_init(&ctx, 0);
	for (;;) {
		if (drain_planes)
			ret = dmux_drm_submit_source_drain_disable(t->pins, panel, crtc, &ctx, &t->disabled);
		else
			ret = dmux_drm_submit_source_disable(t->pins, panel, crtc, &ctx, &t->disabled);
		if (ret != -EDEADLK)
			break;
		ret = drm_modeset_backoff(&ctx);
		if (ret)
			break;
	}
	drm_modeset_drop_locks(&ctx);
	drm_modeset_acquire_fini(&ctx);
	if (ret)
		return ret;
	ret = dmux_drm_wait_crtc_disabled(t->pins, crtc, t->disabled,
					 msecs_to_jiffies(PHN16_DRAIN_MS));
	return ret ? -ENOTRECOVERABLE : 0;
}

static int restore_before_firmware(struct dmux_phn16_provider *p,
	struct phn16_transaction *t, const struct phn16_request *r, unsigned int dst)
{
	struct dmux_drm_destination d = {
		.route = &p->route,
		.panel = dst ? p->route.nv_panel : p->route.intel_panel,
		.source = r->scanout[dst].crtc, .crtc = r->scanout[dst].crtc,
		.disabled = t->disabled, .mode = r->scanout[dst].mode,
	};
	struct drm_modeset_acquire_ctx ctx;
	int ret;

	if (t->firmware_prepared)
		return -ENOTRECOVERABLE;
	if (!t->disabled)
		return 0;
	if (!dst && p->route.intel_aux_held) {
		ret = dmux_drm_reopen_intel_aux(t->pins, &p->route);
		if (ret)
			return ret;
	}
	if (t->enabled)
		return -ENOTRECOVERABLE;
	drm_modeset_acquire_init(&ctx, 0);
	for (;;) {
		ret = dmux_drm_restore_source(t->pins, &d, &ctx, &t->enabled);
		if (ret != -EDEADLK)
			break;
		ret = drm_modeset_backoff(&ctx);
		if (ret)
			break;
	}
	drm_modeset_drop_locks(&ctx);
	drm_modeset_acquire_fini(&ctx);
	if (ret)
		return ret;
	if (!wait_for_completion_timeout(&t->enabled->cleanup_done,
					msecs_to_jiffies(PHN16_DRAIN_MS)) ||
	    !completion_done(&t->enabled->hw_done))
		return -ENOTRECOVERABLE;
	return dmux_drm_wait_scanout(t->pins, d.panel, d.crtc, t->enabled,
				    msecs_to_jiffies(PHN16_DRAIN_MS));
}

static int step_impl(void *data, void *pins, const struct dmux_request *request,
	enum dmux_stage stage, enum dmux_route target,
	const struct dmux_ticket *ticket, struct dmux_reply *reply)
{
	struct dmux_phn16_provider *p = data;
	struct phn16_transaction *t = pins;
	struct phn16_request *r = request->owner;
	unsigned int dst = target == DMUX_B;
	struct drm_connector *panel[2] = { p->route.intel_panel, p->route.nv_panel };
	struct drm_crtc *source = r->scanout[1 - dst].crtc;
	struct dmux_drm_destination destination = {
		.route = &p->route, .source = source, .disabled = t->disabled,
		.panel = panel[dst], .crtc = r->scanout[dst].crtc, .mode = r->scanout[dst].mode,
	};
	bool discrete, rejected;
	u32 rm_status;
	int ret;

	switch (stage) {
	case DMUX_PREPARE:
	case DMUX_VERIFY_ROUTE:
	case DMUX_QUERY:
		ret = dmux_drm_wait_panel_route(t->pins, &p->route, &discrete, PHN16_DRAIN_MS);
		if (ret)
			return ret;
		reply->route = discrete ? DMUX_B : DMUX_A;
		if (stage == DMUX_PREPARE && discrete == dst)
			return -ESTALE;
		return 0;
	case DMUX_QUIESCE:
		return quiesce(t, panel[1 - dst], source, !dst);
	case DMUX_PRE:
	case DMUX_POST:
		ret = dmux_drm_wait_mux_phase_admission(t->pins, source, t->disabled,
					    &p->route, destination.crtc, stage == DMUX_POST,
					    &rm_status, PHN16_DRAIN_MS);
		if (!ret && stage == DMUX_PRE)
			t->firmware_prepared = true;
		return ret;
	case DMUX_SWITCH:
		return dmux_drm_wait_mux_switch_admission(t->pins, source, t->disabled,
						 &p->route, &rm_status, PHN16_DRAIN_MS);
	case DMUX_ENABLE:
		if (!dst) {
			ret = dmux_drm_reopen_intel_aux(t->pins, &p->route);
			if (ret)
				return ret;
		}
		if (t->enabled) {
			drm_crtc_commit_put(t->enabled);
			t->enabled = NULL;
		}
		return dmux_drm_enable_destination(t->pins, &destination, ticket,
						  PHN16_DRAIN_MS, &t->enabled);
	case DMUX_PRESENT:
		ret = dmux_drm_wait_scanout(t->pins, panel[dst], destination.crtc,
					    t->enabled, msecs_to_jiffies(PHN16_DRAIN_MS));
		if (ret)
			return ret;
		ret = dmux_drm_wait_panel_route(t->pins, &p->route, &discrete, PHN16_DRAIN_MS);
		if (ret)
			return ret;
		if (discrete != dst)
			return -ESTALE;
		break;
	case DMUX_ABORT:
		ret = restore_before_firmware(p, t, r, dst);
		if (ret)
			return ret;
		break;
	default:
		return -EINVAL;
	}
	ret = p->hooks.stage(p->data, stage, target, t->pins, &p->route,
			     r->scanout, t->disabled, t->enabled, ticket);
	if (ret && ret != -ENOMSG)
		return ret;
	if (ret == -ENOMSG && stage != DMUX_PRESENT)
		return -ENOTRECOVERABLE;
	rejected = ret == -ENOMSG;
	/* Compositor adoption may sleep. Its acknowledgement cannot replace
	 * a fresh check that the exact pinned scanout and physical route still
	 * match. The compositor must defer new flips until transaction done.
	 */
	if (t->enabled) {
		ret = dmux_drm_wait_scanout(t->pins, panel[dst], destination.crtc,
					    t->enabled, msecs_to_jiffies(PHN16_DRAIN_MS));
		if (ret)
			return -ENOTRECOVERABLE;
	}
	ret = dmux_drm_wait_panel_route(t->pins, &p->route, &discrete, PHN16_DRAIN_MS);
	if (ret || discrete != dst)
		return -ENOTRECOVERABLE;
	/* The exact completed scanout and route were rechecked after waiting.
	 * EIO now asks the transaction core for its one guarded rollback. No
	 * firmware uncertainty is cleared and no reset proof is manufactured.
	 */
	return rejected ? -EIO : 0;
}

static int step(void *data, void *pins, const struct dmux_request *request,
	enum dmux_stage stage, enum dmux_route target,
	const struct dmux_ticket *ticket, struct dmux_reply *reply)
{
	struct dmux_phn16_provider *p = data;
	u64 before = 0, after = 0;
	u64 started_ns = ktime_get_ns(), elapsed_us;
	int before_error = -EOPNOTSUPP, after_error = -EOPNOTSUPP;
	int ret;

	if (stage == DMUX_SWITCH)
		before_error = dmux_platform_read_mux_state(&p->route, &before);
	ret = step_impl(data, pins, request, stage, target, ticket, reply);
	if (stage == DMUX_SWITCH) {
		after_error = dmux_platform_read_mux_state(&p->route, &after);
		/* An observed GPIO is not a completion or quiescence proof. Leave
		 * ret, route uncertainty and transaction resource holds untouched.
		 */
		pr_info("dmux-phn16-gpio tx=%llu op=%llu target=%u before_err=%d before_raw=%llu after_err=%d after_raw=%llu switch_result=%d\n",
			ticket->transaction, ticket->operation, target,
			before_error, before, after_error, after, ret);
	}

	elapsed_us = div_u64(ktime_get_ns() - started_ns, NSEC_PER_USEC);
	pr_info("dmux-phn16 tx=%llu op=%llu stage=%u target=%u result=%d route=%u aux_held=%u uncertain=%u elapsed_us=%llu\n",
		ticket->transaction, ticket->operation, stage, target, ret,
		reply->route, p->route.intel_aux_held, p->route.uncertain, elapsed_us);
	return ret;
}

static int reset_safe(void *data, void *pins)
{
	struct dmux_phn16_provider *p = data;
	struct phn16_transaction *t = pins;
	int ret;

	if (!p->hooks.reset)
		return -EOPNOTSUPP;
	ret = p->hooks.reset(p->data, t->pins, &p->route, t->disabled, t->enabled);
	if (ret)
		return ret;
	if (p->route.intel_aux_held) {
#if IS_ENABLED(CONFIG_DRM_DMUX_AUTH_EPOCH) && IS_REACHABLE(CONFIG_DRM_DISPLAY_HELPER) && IS_ENABLED(CONFIG_DRM_DISPLAY_DP_HELPER)
		ret = drm_dp_aux_handoff_release(p->route.intel_panel, &p->route);
		if (ret)
			return ret;
		p->route.intel_aux_held = false;
#else
		return -EOPNOTSUPP;
#endif
	}
	p->route.uncertain = false;
	return 0;
}

static bool can_destroy(void *data)
{
	struct dmux_phn16_provider *p = data;

	return !p->route.intel_aux_held && !p->route.uncertain;
}

struct dmux_phn16_provider *dmux_phn16_provider_create(
	struct dmux_drm_owner *owner, struct drm_connector *intel,
	struct drm_connector *nvidia, u32 display,
	const struct dmux_phn16_scanout initial[2], u64 generation,
	const struct dmux_phn16_hooks *hooks, void *data)
{
	struct dmux_ops ops = {
		.get_provider = provider_get, .put_provider = provider_put,
		.get_request = request_get, .put_request = request_put, .validate = validate,
		.pin = pin, .unpin = unpin, .step = step, .reset_safe = reset_safe,
		.can_destroy = can_destroy, .plan_validated = true,
		.plan = {
			{ DMUX_PREPARE, DMUX_QUIESCE, DMUX_PRE, DMUX_SWITCH,
			  DMUX_VERIFY_ROUTE, DMUX_POST, DMUX_ENABLE, DMUX_QUERY, DMUX_PRESENT },
			{ DMUX_PREPARE, DMUX_QUIESCE, DMUX_PRE, DMUX_SWITCH,
			  DMUX_VERIFY_ROUTE, DMUX_POST, DMUX_ENABLE, DMUX_QUERY, DMUX_PRESENT },
		},
	};
	struct dmux_phn16_provider *p;
	struct dmux_drm_pins *bootstrap;
	int ret;

	if (!owner || !intel || !nvidia || !initial || !initial[0].fb || !initial[1].fb ||
	    !generation || !hooks || !hooks->get || !hooks->put ||
	    !hooks->validate || !hooks->stage)
		return ERR_PTR(-EINVAL);
	p = kzalloc_obj(*p);
	if (!p)
		return ERR_PTR(-ENOMEM);
	ret = dmux_drm_registered_pins_get(owner, intel->dev, initial[0].fb,
					  nvidia->dev, initial[1].fb, &bootstrap);
	if (ret)
		goto free;
	ret = dmux_drm_bind_platform_panel(bootstrap, intel, nvidia, display, &p->route);
	dmux_drm_pins_put(bootstrap);
	if (ret)
		goto free;

	if (!try_module_get(hooks->owner)) {
		ret = -ENODEV;
		goto free;
	}
	mutex_lock(&provider_lock);
	if (provider_registered) {
		mutex_unlock(&provider_lock);
		module_put(hooks->owner);
		ret = -EBUSY;
		goto free;
	}
	provider_registered = true;
	mutex_unlock(&provider_lock);

	p->owner = owner;
	p->hooks = *hooks;
	p->data = data;
	hooks->get(data);
	kref_init(&p->ref);
	drm_connector_get(intel);
	drm_connector_get(nvidia);
	dmux_drm_owner_get(owner);
	ops.owner = hooks->owner;
	p->group = dmux_group_create(&ops, p, DMUX_A, generation);
	if (IS_ERR(p->group)) {
		ret = PTR_ERR(p->group);
		provider_put(p);
		return ERR_PTR(ret);
	}
	return p;
free:
	kfree(p);
	return ERR_PTR(ret);
}
EXPORT_SYMBOL_GPL(dmux_phn16_provider_create);

int dmux_phn16_provider_reauthorize(struct dmux_phn16_provider *p,
	struct dmux_drm_owner *owner, const struct dmux_phn16_scanout scanout[2],
	enum dmux_route expected)
{
	struct dmux_drm_owner *old;
	struct dmux_drm_pins *pins;
	bool discrete;
	int ret;

	if (!p || !owner || !scanout || !scanout[0].fb || !scanout[1].fb ||
	    (expected != DMUX_A && expected != DMUX_B) ||
	    !dmux_drm_owner_same_devices(p->owner, owner))
		return -EINVAL;
	if (p->route.uncertain)
		return -ENOTRECOVERABLE;
	ret = dmux_drm_registered_pins_get(owner, p->route.intel_panel->dev,
		scanout[0].fb, p->route.nv_panel->dev, scanout[1].fb, &pins);
	if (ret)
		return ret;
	ret = dmux_drm_wait_panel_route(pins, &p->route, &discrete, PHN16_DRAIN_MS);
	if (!ret && (discrete != (expected == DMUX_B) ||
		     p->route.intel_aux_held != discrete))
		ret = -ESTALE;
	if (!ret) {
		dmux_drm_owner_get(owner);
		old = p->owner;
		p->owner = owner;
		dmux_drm_owner_put(old);
	}
	dmux_drm_pins_put(pins);
	return ret;
}
EXPORT_SYMBOL_GPL(dmux_phn16_provider_reauthorize);

int dmux_phn16_provider_destroy(struct dmux_phn16_provider *p)
{
	int ret = dmux_group_destroy(p->group);

	if (!ret)
		provider_put(p);
	return ret;
}
EXPORT_SYMBOL_GPL(dmux_phn16_provider_destroy);

void dmux_phn16_provider_invalidate(struct dmux_phn16_provider *p)
{
	dmux_drm_owner_revoke(p->owner);
	dmux_invalidate(p->group);
}
EXPORT_SYMBOL_GPL(dmux_phn16_provider_invalidate);

int dmux_phn16_release_after_reset(struct dmux_phn16_provider *p)
{
	if (!p)
		return -EINVAL;
	dmux_phn16_provider_invalidate(p);
	return dmux_release_after_reset(p->group);
}
EXPORT_SYMBOL_GPL(dmux_phn16_release_after_reset);

int dmux_phn16_submit(struct dmux_phn16_provider *p, u64 generation,
	enum dmux_route target, const struct dmux_phn16_scanout scanout[2],
	struct dmux_tx **out)
{
	struct dmux_request request = { .generation = generation, .target = target };
	struct phn16_request *r;
	int i, ret;

	if (!out)
		return -EINVAL;
	*out = NULL;
	if (!p || !scanout)
		return -EINVAL;
	for (i = 0; i < 2; i++) {
		struct drm_device *dev = (i ? p->route.nv_panel : p->route.intel_panel)->dev;

		if (!scanout[i].crtc || scanout[i].crtc->dev != dev ||
		    !scanout[i].fb || scanout[i].fb->dev != dev || !scanout[i].mode ||
		    scanout[i].fb->width != scanout[i].mode->hdisplay ||
		    scanout[i].fb->height != scanout[i].mode->vdisplay)
			return -EINVAL;
	}
	r = kzalloc_obj(*r);
	if (!r)
		return -ENOMEM;
	kref_init(&r->ref);
	for (i = 0; i < 2; i++) {
		r->scanout[i] = scanout[i];
		drm_mode_copy(&r->modes[i], scanout[i].mode);
		r->scanout[i].mode = &r->modes[i];
		drm_framebuffer_get(r->scanout[i].fb);
	}
	request.owner = r;
	ret = dmux_submit(p->group, &request, out);
	kref_put(&r->ref, request_free);
	return ret;
}
EXPORT_SYMBOL_GPL(dmux_phn16_submit);
