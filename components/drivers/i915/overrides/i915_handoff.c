// SPDX-License-Identifier: MIT
#include <linux/file.h>
#include <linux/module.h>
#include <linux/pm_runtime.h>
#include <linux/slab.h>
#include <drm/drm_atomic.h>
#include <drm/drm_auth.h>
#include <drm/drm_drv.h>
#include <drm/drm_file.h>
#include <drm/drm_framebuffer.h>
#if IS_ENABLED(OPTIMUS_DRIVER_HANDOFF)
#include "optimux-stock-compat.h"
#endif

#include "display/intel_display.h"
#include "display/intel_display_types.h"
#include "i915_drv.h"
#include "display/intel_display_types.h"
#include "i915_handoff.h"

/* I915 HANDOFF BODY BEGIN: compiled verbatim in boundary KUnit tests. */
struct i915_handoff_pin {
	struct drm_device *dev;
	struct file *file;
	struct drm_framebuffer *fb;
	intel_wakeref_t wakeref;
	u64 generation;
	bool pm_held, borrowed;
};

void i915_handoff_init(struct drm_i915_private *i915)
{
	struct i915_handoff_gate *g = &i915->handoff;

	mutex_init(&g->lock);
	init_completion(&g->drained);
	complete_all(&g->drained);
	g->generation = 1;
	g->borrowers = 0;
	g->blocked = false;
	g->retiring = false;
	g->endpoint = NULL;
	mutex_lock(&i915->drm.master_mutex);
	if (optimus_authority_init(&g->authority, &i915->drm)) {
		g->blocked = true;
		g->retiring = true;
	}
	mutex_unlock(&i915->drm.master_mutex);
}

void i915_handoff_retire(struct drm_i915_private *i915)
{
	struct i915_handoff_gate *g = &i915->handoff;
#if IS_ENABLED(OPTIMUS_DRIVER_HANDOFF)
	struct drm_handoff_endpoint *endpoint;
#endif

	/* No PM, master or modeset locks may be held across this drain. */
	mutex_lock(&g->lock);
#if IS_ENABLED(OPTIMUS_DRIVER_HANDOFF)
	endpoint = g->endpoint;
#endif
	g->endpoint = NULL;
	g->retiring = true;
	g->blocked = true;
	if (g->generation != U64_MAX)
		g->generation++;
	mutex_unlock(&g->lock);
#if IS_ENABLED(OPTIMUS_DRIVER_HANDOFF)
	drm_handoff_endpoint_unregister(endpoint);
#endif
	wait_for_completion(&g->drained);
}

int i915_handoff_suspend_prepare(struct drm_i915_private *i915)
{
	struct i915_handoff_gate *g = &i915->handoff;
	int ret = 0;

	mutex_lock(&g->lock);
	if (g->retiring || g->generation == U64_MAX) {
		ret = -ESHUTDOWN;
	} else if (g->borrowers || g->blocked) {
		ret = -EBUSY;
	} else {
		g->blocked = true;
		g->generation++;
	}
	mutex_unlock(&g->lock);
	return ret;
}

void i915_handoff_resume_complete(struct drm_i915_private *i915)
{
	struct i915_handoff_gate *g = &i915->handoff;

	mutex_lock(&g->lock);
	if (!g->retiring && g->generation != U64_MAX)
		g->blocked = false;
	mutex_unlock(&g->lock);
}

static int i915_handoff_authority_locked(struct drm_device *dev,
					 struct drm_file *priv, u64 epoch)
{
	lockdep_assert_held(&dev->master_mutex);
	if (!priv->is_master || !priv->master || priv->master->lessor ||
	    priv->master != dev->master)
		return -EACCES;
#ifdef OPTIMUS_DRIVER_HANDOFF
	return optimus_authority_validate(&to_i915(dev)->handoff.authority, epoch);
#else
	return -EOPNOTSUPP;
#endif
	return 0;
}

static int i915_handoff_gate_check(struct i915_handoff_gate *g)
{
	lockdep_assert_held(&g->lock);
	if (g->retiring || g->generation == U64_MAX)
		return -ESHUTDOWN;
	if (g->blocked)
		return -EBUSY;
	return 0;
}

void i915_handoff_pin_put(struct i915_handoff_pin *pin)
{
	struct drm_i915_private *i915;
	struct i915_handoff_gate *g;

	if (!pin)
		return;
	i915 = to_i915(pin->dev);
	g = &i915->handoff;
	/* Framebuffer destruction and tracked RPM cleanup precede the final
	 * borrow release. Removal cannot tear down display/PM while they run.
	 */
	if (pin->fb)
		drm_framebuffer_put(pin->fb);
	if (pin->wakeref)
		intel_runtime_pm_put(&i915->runtime_pm, pin->wakeref);
	if (pin->pm_held)
		pm_runtime_put_autosuspend(pin->dev->dev);
	fput(pin->file);
	if (pin->borrowed) {
		mutex_lock(&g->lock);
		if (!--g->borrowers)
			complete_all(&g->drained);
		mutex_unlock(&g->lock);
	}
	drm_dev_put(pin->dev);
	kfree(pin);
}

int i915_handoff_pin_get(struct drm_device *dev, struct file *file,
			 u64 master_epoch, struct drm_framebuffer *fb,
			 struct i915_handoff_pin **out)
{
	struct drm_i915_private *i915;
	struct i915_handoff_gate *g;
	struct i915_handoff_pin *pin;
	struct drm_file *priv;
	u64 generation = 0;
	int idx, ret;
	bool initial = true;

	if (!out)
		return -EINVAL;
	*out = NULL;
	if (!IS_ENABLED(OPTIMUS_DRIVER_HANDOFF))
		return -EOPNOTSUPP;
	if (!dev || !i915_handoff_is_device(dev) || !file ||
	    file->f_op != dev->driver->fops || !fb || fb->dev != dev)
		return -EINVAL;
	priv = file->private_data;
	if (!priv || priv->filp != file || !priv->minor ||
	    priv->minor->dev != dev || !drm_is_primary_client(priv))
		return -EINVAL;
	pin = kzalloc_obj(*pin);
	if (!pin)
		return -ENOMEM;
	pin->dev = dev;
	pin->file = get_file(file);
	drm_dev_get(dev);
	/* i915 is embedded in the DRM allocation. The held DRM reference keeps
	 * the gate address alive; only a borrow protects its display resources.
	 */
	i915 = to_i915(dev);
	g = &i915->handoff;
admit:
	if (!drm_dev_enter(dev, &idx)) {
		ret = -ENODEV;
		goto fail;
	}
	if (!mutex_trylock(&dev->master_mutex)) {
		ret = -EAGAIN;
		goto exit_srcu;
	}
	ret = i915_handoff_authority_locked(dev, priv, master_epoch);
	if (ret)
		goto exit_master;
	if (!mutex_trylock(&g->lock)) {
		ret = -EAGAIN;
		goto exit_master;
	}
	ret = i915_handoff_gate_check(g);
	if (ret)
		goto exit_gate;
	if (initial) {
		generation = g->generation;
	} else {
		if (generation != g->generation) {
			ret = -ESTALE;
			goto exit_gate;
		}
		if (g->borrowers == UINT_MAX) {
			ret = -EOVERFLOW;
			goto exit_gate;
		}
		/* Non-resuming Intel API tracks its own wakeref and PM count. The
		 * external PM reference was acquired outside all admission locks.
		 */
		pin->wakeref = intel_runtime_pm_get_if_active(&i915->runtime_pm);
		if (!pin->wakeref) {
			ret = -EAGAIN;
			goto exit_gate;
		}
		if (!g->borrowers++)
			reinit_completion(&g->drained);
		pin->borrowed = true;
		pin->generation = generation;
		drm_framebuffer_get(fb);
		pin->fb = fb;
	}
exit_gate:
	mutex_unlock(&g->lock);
exit_master:
	mutex_unlock(&dev->master_mutex);
exit_srcu:
	drm_dev_exit(idx);
	if (ret)
		goto fail;
	if (initial) {
		/* No gate borrow is held while resume might need a remove/PM lock. */
		ret = pm_runtime_resume_and_get(dev->dev);
		if (ret < 0)
			goto fail;
		pin->pm_held = true;
		initial = false;
		goto admit;
	}
	*out = pin;
	return 0;
fail:
	i915_handoff_pin_put(pin);
	return ret;
}

#if IS_ENABLED(OPTIMUS_DRIVER_HANDOFF)
static int i915_registered_pin(struct drm_device *dev, struct file *file,
			       u64 epoch, struct drm_framebuffer *fb, void **out)
{
	struct i915_handoff_pin *pin = NULL;
	int ret = i915_handoff_pin_get(dev, file, epoch, fb, &pin);

	*out = pin;
	return ret;
}

static void i915_registered_unpin(void *pin)
{
	i915_handoff_pin_put(pin);
}

struct i915_commit_admission {
	struct i915_handoff_pin *pin;
	const struct drm_handoff_admission *peer;
};

static int i915_commit_enter(void *data)
{
	struct i915_commit_admission *admission = data;
	struct i915_handoff_pin *pin = admission->pin;
	struct i915_handoff_gate *g = &to_i915(pin->dev)->handoff;
	int ret;

	ret = admission->peer->enter(admission->peer->data);
	if (ret)
		return ret;

	ret = -EAGAIN;
	if (mutex_trylock(&g->lock)) {
		ret = i915_handoff_gate_check(g);
		if (!ret && pin->generation != g->generation)
			ret = -ESTALE;
		if (!ret)
			return 0;
		mutex_unlock(&g->lock);
	}
	admission->peer->leave(admission->peer->data);
	return ret;
}

static void i915_commit_leave(void *data)
{
	struct i915_commit_admission *admission = data;

	mutex_unlock(&to_i915(admission->pin->dev)->handoff.lock);
	admission->peer->leave(admission->peer->data);
}

static int i915_registered_commit(void *data, struct drm_atomic_commit *state,
				  const struct drm_handoff_admission *peer)
{
	struct i915_handoff_pin *pin = data;
	struct i915_commit_admission context = { .pin = pin, .peer = peer };
	const struct intel_atomic_admission admission = {
		.enter = i915_commit_enter, .leave = i915_commit_leave, .data = &context,
	};

	if (pin->dev != state->dev || !pin->borrowed)
		return -EINVAL;

	return intel_atomic_commit_guarded(pin->dev, state, &admission);
}
#endif

void i915_handoff_master_set(struct drm_device *dev, struct drm_file *file, bool opened)
{
	optimus_authority_changed(&to_i915(dev)->handoff.authority);
}
void i915_handoff_master_drop(struct drm_device *dev, struct drm_file *file)
{
	optimus_authority_changed(&to_i915(dev)->handoff.authority);
}
static int i915_handoff_epoch(struct drm_device *dev, u64 *epoch)
{
	return optimus_authority_read(&to_i915(dev)->handoff.authority, epoch);
}
static int i915_handoff_psr(void *opaque, const struct drm_crtc_commit *commit)
{
	struct i915_handoff_pin *pin = opaque;
	struct i915_handoff_gate *g = &to_i915(pin->dev)->handoff;
	struct drm_crtc_state *state;
	int ret;
	if (commit->crtc->dev != pin->dev || !pin->borrowed)
		return -EINVAL;
	drm_modeset_lock_assert_held(&commit->crtc->mutex);
	if (!mutex_trylock(&g->lock))
		return -EAGAIN;
	ret = i915_handoff_gate_check(g);
	if (!ret && pin->generation != g->generation)
		ret = -ESTALE;
	state = commit->crtc->state;
	if (!ret && (!state || state->commit != commit || state->enable || state->active))
		ret = -ESTALE;
	if (!ret && !completion_done(&commit->cleanup_done))
		ret = -EAGAIN;
	if (!ret)
		ret = to_intel_crtc_state(state)->handoff_psr_exit;
	mutex_unlock(&g->lock);
	return ret;
}
static int i915_handoff_aux(void *opaque, struct drm_connector *panel,
	const void *owner, enum optimus_aux_action action)
{
	struct i915_handoff_pin *pin = opaque;
	struct i915_handoff_gate *g = &to_i915(pin->dev)->handoff;
	struct intel_dp *dp;
	int ret;
	if (panel->dev != pin->dev || !pin->borrowed || !owner ||
	    panel->connector_type != DRM_MODE_CONNECTOR_eDP)
		return -EINVAL;
	if (!mutex_trylock(&g->lock))
		return -EAGAIN;
	ret = i915_handoff_gate_check(g);
	if (!ret && pin->generation != g->generation)
		ret = -ESTALE;
	if (ret)
		goto unlock_gate;
	dp = intel_attached_dp(to_intel_connector(panel));
	if (!dp || dp->aux.drm_dev != pin->dev || dp->aux.is_remote ||
	    !panel->ddc || panel->ddc != &dp->aux.ddc) {
		ret = -EINVAL;
		goto unlock_gate;
	}
	if (action == OPTIMUS_AUX_RELEASE)
		mutex_lock(&dp->aux.hw_mutex);
	else if (!mutex_trylock(&dp->aux.hw_mutex)) {
		ret = -EAGAIN;
		goto unlock_gate;
	}
	if (action == OPTIMUS_AUX_HOLD) {
		if (dp->handoff_aux_owner)
			ret = -EBUSY;
		else
			dp->handoff_aux_owner = owner;
	} else if (dp->handoff_aux_owner != owner) {
		ret = -ESTALE;
	} else {
		dp->handoff_aux_owner = NULL;
	}
	mutex_unlock(&dp->aux.hw_mutex);
unlock_gate:
	mutex_unlock(&g->lock);
	return ret;
}

int i915_handoff_publish(struct drm_i915_private *i915)
{
#if IS_ENABLED(OPTIMUS_DRIVER_HANDOFF)
	static const struct drm_handoff_endpoint_ops ops = {
		.abi_version = OPTIMUS_HANDOFF_ABI,
		.authority_epoch = i915_handoff_epoch,
		.psr_exit = i915_handoff_psr,
		.aux = i915_handoff_aux,
		.owner = THIS_MODULE,
		.pin = i915_registered_pin, .unpin = i915_registered_unpin,
	};
	struct i915_handoff_gate *g = &i915->handoff;
	struct drm_handoff_endpoint *endpoint;
	u64 generation;
	int ret;

	mutex_lock(&g->lock);
	ret = i915_handoff_gate_check(g);
	if (!ret && g->endpoint)
		ret = -EALREADY;
	generation = g->generation;
	mutex_unlock(&g->lock);
	if (ret)
		return ret;
	endpoint = drm_handoff_endpoint_register_commit(&i915->drm, &ops,
							 i915_registered_commit);
	if (IS_ERR(endpoint))
		return PTR_ERR(endpoint);
	mutex_lock(&g->lock);
	ret = i915_handoff_gate_check(g);
	if (!ret && g->generation != generation)
		ret = -ESTALE;
	if (!ret)
		g->endpoint = endpoint;
	mutex_unlock(&g->lock);
	if (ret)
		drm_handoff_endpoint_unregister(endpoint);
	return ret;
#else
	return -EOPNOTSUPP;
#endif
}

/* I915 HANDOFF BODY END */
