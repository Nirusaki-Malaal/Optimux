// SPDX-License-Identifier: MIT
#include <linux/fs.h>
#include <linux/kref.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/slab.h>
#include <drm/drm_atomic.h>
#include <drm/drm_connector.h>
#include <drm/drm_crtc.h>
#include "registry.h"
#include <drm/drm_drv.h>
#include <drm/drm_framebuffer.h>
#include <drm/drm_file.h>
#include <drm/drm_modes.h>

struct optimus_handoff_endpoint {
	struct kref ref;
	struct list_head link;
	struct drm_device *dev;
	struct optimus_handoff_endpoint_ops ops;
	optimus_handoff_commit_fn commit;
	optimus_handoff_switch_fn submit_switch;
	optimus_handoff_route_fn read_route;
	optimus_handoff_identity_fn read_identity;
	optimus_handoff_phase_fn run_phase;
	bool online;
};

static LIST_HEAD(handoff_endpoints);
/* Protects publication and lookup/module-reference admission. Never held
 * across a driver callback, PM operation or reference destructor.
 */
static DEFINE_MUTEX(handoff_endpoints_lock);

static void endpoint_free(struct kref *ref)
{
	struct optimus_handoff_endpoint *ep = container_of(ref, struct optimus_handoff_endpoint, ref);

	drm_dev_put(ep->dev);
	kfree(ep);
}

struct optimus_handoff_endpoint *optimus_handoff_endpoint_register_phases(struct drm_device *dev,
	const struct optimus_handoff_endpoint_ops *ops, optimus_handoff_commit_fn commit,
	optimus_handoff_switch_fn submit_switch, optimus_handoff_route_fn read_route,
	optimus_handoff_identity_fn read_identity, optimus_handoff_phase_fn run_phase)
{
	struct optimus_handoff_endpoint *ep, *entry;
	int idx, ret = 0;

	if (!dev || !ops || ops->abi_version != OPTIMUS_HANDOFF_ABI || !ops->pin || !ops->unpin || !ops->authority_epoch || !dev->driver->fops ||
	    ops->owner != dev->driver->fops->owner ||
	    !drm_core_check_feature(dev, DRIVER_MODESET))
		return ERR_PTR(-EINVAL);
	ep = kzalloc(sizeof(*ep), GFP_KERNEL);
	if (!ep)
		return ERR_PTR(-ENOMEM);
	if (!drm_dev_enter(dev, &idx)) {
		kfree(ep);
		return ERR_PTR(-ENODEV);
	}
	kref_init(&ep->ref);
	ep->dev = dev;
	ep->ops = *ops;
	ep->commit = commit;
	ep->submit_switch = submit_switch;
	ep->read_route = read_route;
	ep->read_identity = read_identity;
	ep->run_phase = run_phase;
	drm_dev_get(dev);
	mutex_lock(&handoff_endpoints_lock);
	list_for_each_entry(entry, &handoff_endpoints, link) {
		if (entry->dev == dev) {
			ret = -EEXIST;
			break;
		}
	}
	if (!ret) {
		WRITE_ONCE(ep->online, true);
		list_add_tail(&ep->link, &handoff_endpoints);
	}
	mutex_unlock(&handoff_endpoints_lock);
	drm_dev_exit(idx);
	if (ret) {
		kref_put(&ep->ref, endpoint_free);
		return ERR_PTR(ret);
	}
	return ep;
}
EXPORT_SYMBOL_GPL(optimus_handoff_endpoint_register_phases);

struct optimus_handoff_endpoint *optimus_handoff_endpoint_register_panel(struct drm_device *dev,
	const struct optimus_handoff_endpoint_ops *ops, optimus_handoff_commit_fn commit,
	optimus_handoff_switch_fn submit_switch, optimus_handoff_route_fn read_route,
	optimus_handoff_identity_fn read_identity)
{
	return optimus_handoff_endpoint_register_phases(dev, ops, commit, submit_switch,
		read_route, read_identity, NULL);
}
EXPORT_SYMBOL_GPL(optimus_handoff_endpoint_register_panel);

struct optimus_handoff_endpoint *optimus_handoff_endpoint_register_mux(struct drm_device *dev,
	const struct optimus_handoff_endpoint_ops *ops, optimus_handoff_commit_fn commit,
	optimus_handoff_switch_fn submit_switch, optimus_handoff_route_fn read_route)
{
	return optimus_handoff_endpoint_register_panel(dev, ops, commit, submit_switch, read_route, NULL);
}
EXPORT_SYMBOL_GPL(optimus_handoff_endpoint_register_mux);

struct optimus_handoff_endpoint *optimus_handoff_endpoint_register_switch(struct drm_device *dev,
	const struct optimus_handoff_endpoint_ops *ops, optimus_handoff_commit_fn commit,
	optimus_handoff_switch_fn submit_switch)
{
	return optimus_handoff_endpoint_register_mux(dev, ops, commit, submit_switch, NULL);
}
EXPORT_SYMBOL_GPL(optimus_handoff_endpoint_register_switch);

struct optimus_handoff_endpoint *optimus_handoff_endpoint_register_commit(struct drm_device *dev,
	const struct optimus_handoff_endpoint_ops *ops, optimus_handoff_commit_fn commit)
{
	return optimus_handoff_endpoint_register_switch(dev, ops, commit, NULL);
}
EXPORT_SYMBOL_GPL(optimus_handoff_endpoint_register_commit);

struct optimus_handoff_endpoint *optimus_handoff_endpoint_register(struct drm_device *dev,
					const struct optimus_handoff_endpoint_ops *ops)
{
	return optimus_handoff_endpoint_register_commit(dev, ops, NULL);
}
EXPORT_SYMBOL_GPL(optimus_handoff_endpoint_register);

void optimus_handoff_endpoint_unregister(struct optimus_handoff_endpoint *ep)
{
	if (!ep)
		return;
	mutex_lock(&handoff_endpoints_lock);
	WRITE_ONCE(ep->online, false);
	list_del_init(&ep->link);
	mutex_unlock(&handoff_endpoints_lock);
	/* Registration has no provider-module reference to release. */
	kref_put(&ep->ref, endpoint_free);
}
EXPORT_SYMBOL_GPL(optimus_handoff_endpoint_unregister);

struct optimus_handoff_endpoint *optimus_handoff_endpoint_lookup(struct drm_device *dev)
{
	struct optimus_handoff_endpoint *ep, *result = ERR_PTR(-ENODEV);

	mutex_lock(&handoff_endpoints_lock);
	list_for_each_entry(ep, &handoff_endpoints, link) {
		if (ep->dev != dev)
			continue;
		if (try_module_get(ep->ops.owner)) {
			kref_get(&ep->ref);
			result = ep;
		}
		break;
	}
	mutex_unlock(&handoff_endpoints_lock);
	return result;
}
EXPORT_SYMBOL_GPL(optimus_handoff_endpoint_lookup);

void optimus_handoff_endpoint_put(struct optimus_handoff_endpoint *ep)
{
	struct module *owner;

	if (!ep)
		return;
	owner = ep->ops.owner;
	kref_put(&ep->ref, endpoint_free);
	module_put(owner);
}
EXPORT_SYMBOL_GPL(optimus_handoff_endpoint_put);

bool optimus_handoff_endpoint_available(struct optimus_handoff_endpoint *ep)
{
	return ep && READ_ONCE(ep->online);
}
EXPORT_SYMBOL_GPL(optimus_handoff_endpoint_available);

int optimus_handoff_endpoint_pin(struct optimus_handoff_endpoint *ep,
	struct file *file, u64 master_epoch, struct drm_framebuffer *fb, void **out)
{
	void *pin = NULL;
	int ret;

	if (!out)
		return -EINVAL;
	*out = NULL;
	if (!ep || !file || !fb || fb->dev != ep->dev ||
	    file->f_op != ep->dev->driver->fops)
		return -EINVAL;
	if (!optimus_handoff_endpoint_available(ep))
		return -ENODEV;
	ret = ep->ops.pin(ep->dev, file, master_epoch, fb, &pin);
	if (ret > 0 || (!ret && !pin))
		ret = -EPROTO;
	if (!ret && !optimus_handoff_endpoint_available(ep))
		ret = -ENODEV;
	if (ret) {
		if (pin)
			ep->ops.unpin(pin);
		return ret;
	}
	*out = pin;
	return 0;
}
EXPORT_SYMBOL_GPL(optimus_handoff_endpoint_pin);

void optimus_handoff_endpoint_unpin(struct optimus_handoff_endpoint *ep, void *pin)
{
	if (pin)
		ep->ops.unpin(pin);
}
EXPORT_SYMBOL_GPL(optimus_handoff_endpoint_unpin);

int optimus_handoff_endpoint_commit(struct optimus_handoff_endpoint *ep, void *pin,
	struct optimus_atomic_commit *state, const struct optimus_handoff_admission *admission)
{
	if (!ep || !pin || !state || state->dev != ep->dev ||
	    !admission || !admission->enter || !admission->leave)
		return -EINVAL;
	if (!optimus_handoff_endpoint_available(ep))
		return -ENODEV;
	if (!ep->commit)
		return -EOPNOTSUPP;
	/* Once submitted, loss of publication is not a submission error. */
	return ep->commit(pin, state, admission);
}
EXPORT_SYMBOL_GPL(optimus_handoff_endpoint_commit);

static int optimus_handoff_check_panel(struct optimus_handoff_endpoint *ep, void *pin,
	struct drm_connector *panel, u32 display)
{
	if (!ep || !pin || !panel || panel->dev != ep->dev ||
	    panel->connector_type != DRM_MODE_CONNECTOR_eDP ||
	    !display || (display & (display - 1)))
		return -EINVAL;
	if (!optimus_handoff_endpoint_available(ep))
		return -ENODEV;
	return 0;
}

int optimus_handoff_endpoint_switch(struct optimus_handoff_endpoint *ep, void *pin,
	struct drm_connector *panel, u32 display, bool discrete, u32 *rm_status)
{
	int ret;

	if (!rm_status)
		return -EINVAL;
	*rm_status = 0;
	ret = optimus_handoff_check_panel(ep, pin, panel, display);
	if (ret)
		return ret;
	if (!ep->submit_switch)
		return -EOPNOTSUPP;
	return ep->submit_switch(pin, panel, display, discrete, rm_status);
}
EXPORT_SYMBOL_GPL(optimus_handoff_endpoint_switch);


int optimus_handoff_endpoint_read_route(struct optimus_handoff_endpoint *ep, void *pin,
	struct drm_connector *panel, u32 display, bool *discrete)
{
	struct optimus_handoff_panel_state state;
	int ret;

	if (!discrete)
		return -EINVAL;
	ret = optimus_handoff_check_panel(ep, pin, panel, display);
	if (ret)
		return ret;
	if (ep->read_route)
		return ep->read_route(pin, panel, display, discrete);
	ret = optimus_handoff_endpoint_read_identity(ep, pin, panel, display, &state);
	if (!ret)
		*discrete = state.discrete;
	return ret;
}
EXPORT_SYMBOL_GPL(optimus_handoff_endpoint_read_route);

int optimus_handoff_endpoint_read_identity(struct optimus_handoff_endpoint *ep, void *pin,
	struct drm_connector *panel, u32 display, struct optimus_handoff_panel_state *out)
{
	int ret;

	if (!out)
		return -EINVAL;
	*out = (struct optimus_handoff_panel_state) {};
	ret = optimus_handoff_check_panel(ep, pin, panel, display);
	if (ret)
		return ret;
	if (!ep->read_identity)
		return -EOPNOTSUPP;
	ret = ep->read_identity(pin, panel, display, out);
	if (!ret && !out->acpi_id)
		return -ENODATA;
	return ret;
}
EXPORT_SYMBOL_GPL(optimus_handoff_endpoint_read_identity);

int optimus_handoff_endpoint_run_phase(struct optimus_handoff_endpoint *ep, void *pin,
	struct drm_connector *panel, u32 display, bool discrete, bool post, u32 *rm_status)
{
	int ret;

	if (!rm_status)
		return -EINVAL;
	*rm_status = 0;
	ret = optimus_handoff_check_panel(ep, pin, panel, display);
	if (ret)
		return ret;
	if (!ep->run_phase)
		return -EOPNOTSUPP;
	return ep->run_phase(pin, panel, display, discrete, post, rm_status);
}
EXPORT_SYMBOL_GPL(optimus_handoff_endpoint_run_phase);

/* Match an existing publication's fops before reading file-private DRM
 * data. This prevents arbitrary descriptors from supplying a fake drm_file.
 */
struct optimus_handoff_endpoint *optimus_handoff_endpoint_from_file(struct file *file,
	struct drm_device **device)
{
	struct optimus_handoff_endpoint *ep, *result = ERR_PTR(-ENODEV);
	struct drm_file *priv;

	if (!file || !device)
		return ERR_PTR(-EINVAL);
	*device = NULL;
	mutex_lock(&handoff_endpoints_lock);
	list_for_each_entry(ep, &handoff_endpoints, link) {
		if (file->f_op != ep->dev->driver->fops)
			continue;
		priv = file->private_data;
		if (!priv || priv->filp != file || !priv->minor ||
		    priv->minor->dev != ep->dev)
			continue;
		if (!drm_is_primary_client(priv)) {
			result = ERR_PTR(-EACCES);
			break;
		}
		if (!try_module_get(ep->ops.owner))
			break;
		kref_get(&ep->ref);
		result = ep;
		*device = ep->dev;
		break;
	}
	mutex_unlock(&handoff_endpoints_lock);
	return result;
}
EXPORT_SYMBOL_GPL(optimus_handoff_endpoint_from_file);

int optimus_handoff_endpoint_epoch(struct optimus_handoff_endpoint *ep, u64 *epoch)
{
	int ret;
	if (!ep || !epoch)
		return -EINVAL;
	*epoch = 0;
	lockdep_assert_held(&ep->dev->master_mutex);
	if (!optimus_handoff_endpoint_available(ep))
		return -ENODEV;
	ret = ep->ops.authority_epoch(ep->dev, epoch);
	if (ret > 0 || (!ret && !*epoch))
		ret = -EPROTO;
	if (!ret && *epoch == U64_MAX)
		ret = -EOVERFLOW;
	if (ret)
		*epoch = 0;
	return ret;
}
EXPORT_SYMBOL_GPL(optimus_handoff_endpoint_epoch);

int optimus_handoff_endpoint_psr(struct optimus_handoff_endpoint *ep,
	void *pin, const struct drm_crtc_commit *commit)
{
	if (!ep || !pin || !commit || !commit->crtc || commit->crtc->dev != ep->dev)
		return -EINVAL;
	if (!optimus_handoff_endpoint_available(ep))
		return -ENODEV;
	if (!ep->ops.psr_exit)
		return -EOPNOTSUPP;
	return ep->ops.psr_exit(pin, commit);
}
EXPORT_SYMBOL_GPL(optimus_handoff_endpoint_psr);

int optimus_handoff_endpoint_aux(struct optimus_handoff_endpoint *ep,
	void *pin, struct drm_connector *panel, const void *owner, enum optimus_aux_action action)
{
	if (!ep || !pin || !panel || !owner || panel->dev != ep->dev ||
	    panel->connector_type != DRM_MODE_CONNECTOR_eDP ||
	    action < OPTIMUS_AUX_HOLD || action > OPTIMUS_AUX_RELEASE)
		return -EINVAL;
	if (!optimus_handoff_endpoint_available(ep))
		return -ENODEV;
	if (!ep->ops.aux)
		return -EOPNOTSUPP;
	return ep->ops.aux(pin, panel, owner, action);
}
EXPORT_SYMBOL_GPL(optimus_handoff_endpoint_aux);

MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("External Optimus endpoint registry for stock DRM kernels");
