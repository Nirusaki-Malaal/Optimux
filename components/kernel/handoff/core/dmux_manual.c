// SPDX-License-Identifier: GPL-2.0-only
#include <linux/compat.h>
#include <linux/completion.h>
#include <linux/kref.h>
#include <linux/slab.h>
#include <drm/drm_connector.h>
#include <linux/file.h>
#include <linux/fs.h>
#include <linux/miscdevice.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/uaccess.h>
#include <drm/drm_crtc.h>
#include <drm/drm_device.h>
#include <drm/drm_drv.h>
#include <drm/drm_file.h>
#include <drm/drm_framebuffer.h>
#include <drm/drm_modes.h>
#include "dmux_phn16_provider.h"
#include "drm_display_handoff.h"
#include "dmux_manual.h"
#include "dmux_manual_uapi.h"

static DEFINE_MUTEX(manual_lock);
/* Serializes native BIND/UNBIND without holding the ioctl lookup lock
 * across provider destruction and its callbacks.
 */
static DEFINE_MUTEX(binding_lock);
struct manual_binding {
	struct kref ref;
	struct mutex lock;
	struct completion observed;
	struct dmux_manual_observation pending;
	bool waiting, acknowledged, rejected, operator_visible;
};
static struct manual_binding *manual_binding;
static struct dmux_phn16_provider *manual_provider;
static struct drm_device *manual_devices[2];
static struct file *manual_files[2];
static struct dmux_tx *manual_tx;
static bool manual_withdrawing;

/* Never interpret private_data until exact file identity is authenticated. */
static int authenticate(const s32 descriptors[2])
{
	struct file *file;
	int i;

	if (!manual_provider || manual_withdrawing)
		return -ENODEV;
	for (i = 0; i < 2; i++) {
		file = fget(descriptors[i]);
		if (!file)
			return -EBADF;
		if (file != manual_files[i]) {
			fput(file);
			return -EACCES;
		}
		fput(file);
	}
	return 0;
}

static int submit(const struct dmux_manual_request *request, struct dmux_tx **retired)
{
	struct dmux_phn16_scanout scanout[2] = {};
	struct drm_display_mode mode[2] = {};
	struct dmux_snapshot snapshot;
	struct dmux_tx *tx;
	int i, ret, entered[2];

	if (request->abi != DMUX_MANUAL_ABI ||
	    (request->target != DMUX_MANUAL_INTEL && request->target != DMUX_MANUAL_NVIDIA) ||
	    memchr_inv(request->reserved, 0, sizeof(request->reserved)))
		return -EINVAL;
	ret = authenticate(request->drm_fd);
	if (ret)
		return ret;
	if (manual_tx) {
		dmux_snapshot(manual_tx, &snapshot);
		if (!snapshot.done || snapshot.pins_held)
			return -EBUSY;
	}
	for (i = 0; i < 2; i++) {
		if (!drm_dev_enter(manual_devices[i], &entered[i])) {
			ret = -ENODEV;
			goto exit_devices;
		}
	}
	for (i = 0; i < 2; i++) {
		struct drm_file *file = manual_files[i]->private_data;

		scanout[i].crtc = drm_crtc_find(manual_devices[i], file, request->scanout[i].crtc_id);
		if (!scanout[i].crtc) {
			ret = -ENOENT;
			goto put_buffers;
		}
		scanout[i].fb = drm_framebuffer_lookup(manual_devices[i], file,
						      request->scanout[i].framebuffer_id);
		if (!scanout[i].fb) {
			ret = -ENOENT;
			goto put_buffers;
		}
		ret = drm_handoff_mode_from_user(manual_devices[i], &mode[i], &request->scanout[i].mode);
		if (ret)
			goto put_buffers;
		scanout[i].mode = &mode[i];
	}
	ret = dmux_phn16_submit(manual_provider, request->generation, request->target, scanout, &tx);
	if (!ret) {
		*retired = manual_tx;
		manual_tx = tx;
	}
put_buffers:
	for (i = 0; i < 2; i++)
		if (scanout[i].fb)
			drm_framebuffer_put(scanout[i].fb);
	i = 2;
exit_devices:
	while (i--)
		drm_dev_exit(entered[i]);
	return ret;
}

static void binding_free(struct kref *ref)
{
	struct manual_binding *binding = container_of(ref, struct manual_binding, ref);

	kfree(binding);
}

static void binding_get(void *data)
{
	struct manual_binding *binding = data;

	kref_get(&binding->ref);
}

static void binding_put(void *data)
{
	struct manual_binding *binding = data;

	kref_put(&binding->ref, binding_free);
}

static int binding_validate(void *data, enum dmux_route target)
{
	/* The provider already checks both current authority epochs. Every
	 * stage checks the reserved endpoints again at its driver boundary.
	 */
	return target == DMUX_A || target == DMUX_B ? 0 : -EINVAL;
}

static int binding_stage(void *data, enum dmux_stage stage, enum dmux_route target,
	struct dmux_drm_pins *pins, const struct dmux_drm_panel_route *panel,
	const struct dmux_phn16_scanout scanout[2], struct drm_crtc_commit *disabled,
	struct drm_crtc_commit *enabled, const struct dmux_ticket *ticket)
{
	struct manual_binding *binding = data;
	bool acknowledged;

	if (stage != DMUX_PRESENT && stage != DMUX_ABORT)
		return -EINVAL;
	mutex_lock(&binding->lock);
	reinit_completion(&binding->observed);
	binding->pending = (struct dmux_manual_observation) {
		.abi = DMUX_MANUAL_ABI, .transaction = ticket->transaction,
		.operation = ticket->operation, .generation = ticket->generation,
		.stage = stage, .route = target,
	};
	binding->acknowledged = false;
	binding->rejected = false;
	binding->operator_visible = false;
	binding->waiting = true;
	mutex_unlock(&binding->lock);
	/* This callback only observes userspace; it launches no hardware work.
	 * Missing/rejected visibility is reported separately. The provider must
	 * freshly establish quiescence and route before considering rollback.
	 */
	wait_for_completion_timeout(&binding->observed, msecs_to_jiffies(30000));
	mutex_lock(&binding->lock);
	acknowledged = binding->acknowledged;
	binding->waiting = false;
	mutex_unlock(&binding->lock);
	return acknowledged ? 0 : -ENOMSG;
}

static int bind_native(const struct dmux_manual_bind *request)
{
	static const struct dmux_phn16_hooks hooks = {
		.owner = THIS_MODULE, .get = binding_get, .put = binding_put,
		.validate = binding_validate, .stage = binding_stage,
	};
	struct drm_handoff_endpoint *endpoint[2] = {};
	struct drm_device *device[2];
	struct file *files[2] = {};
	struct drm_connector *panel[2] = {};
	struct dmux_phn16_scanout scanout[2] = {};
	struct drm_display_mode mode[2];
	struct dmux_drm_owner *owner = NULL;
	struct dmux_phn16_provider *provider;
	struct manual_binding *binding;
	int i, ret = 0, entered[2], count = 0;

	if (request->abi != DMUX_MANUAL_ABI || !request->generation || request->padding ||
	    memchr_inv(request->reserved, 0, sizeof(request->reserved)))
		return -EINVAL;
	binding = kzalloc(sizeof(*binding), GFP_KERNEL);
	if (!binding)
		return -ENOMEM;
	kref_init(&binding->ref);
	mutex_init(&binding->lock);
	init_completion(&binding->observed);
	mutex_lock(&binding_lock);
	mutex_lock(&manual_lock);
	if (manual_provider)
		ret = -EBUSY;
	mutex_unlock(&manual_lock);
	if (ret)
		goto out;
	for (i = 0; i < 2; i++) {
		files[i] = fget(request->drm_fd[i]);
		if (!files[i]) {
			ret = -EBADF;
			goto out;
		}
		endpoint[i] = drm_handoff_endpoint_from_file(files[i], &device[i]);
		if (IS_ERR(endpoint[i])) {
			ret = PTR_ERR(endpoint[i]);
			endpoint[i] = NULL;
			goto out;
		}
	}
	for (i = 0; i < 2; i++) {
		if (!drm_dev_enter(device[i], &entered[i])) {
			ret = -ENODEV;
			goto out;
		}
		count++;
	}
	for (i = 0; i < 2; i++) {
		/* File type is proven by the published endpoint lookup. */
		struct drm_file *priv = files[i]->private_data;
		panel[i] = drm_connector_lookup(device[i], priv, request->connector_id[i]);
		scanout[i].crtc = drm_crtc_find(device[i], priv, request->scanout[i].crtc_id);
		scanout[i].fb = drm_framebuffer_lookup(device[i], priv,
			request->scanout[i].framebuffer_id);
		if (!panel[i] || !scanout[i].crtc || !scanout[i].fb) {
			ret = -ENOENT;
			goto out;
		}
		ret = drm_handoff_mode_from_user(device[i], &mode[i], &request->scanout[i].mode);
		if (ret)
			goto out;
		scanout[i].mode = &mode[i];
	}
	owner = dmux_drm_owner_create(device[0], files[0], device[1], files[1]);
	if (IS_ERR(owner)) {
		ret = PTR_ERR(owner);
		owner = NULL;
		goto out;
	}
	provider = dmux_phn16_provider_create(owner, panel[0], panel[1], request->display,
		scanout, request->generation, &hooks, binding);
	if (IS_ERR(provider)) {
		ret = PTR_ERR(provider);
		goto out;
	}
	ret = dmux_manual_register(provider, files[0], files[1]);
	if (ret) {
		/* No requests were exposed, so this provider is idle. */
		WARN_ON(dmux_phn16_provider_destroy(provider));
		goto out;
	}
	mutex_lock(&manual_lock);
	manual_binding = binding;
	binding_get(binding);
	mutex_unlock(&manual_lock);
out:
	while (count--)
		drm_dev_exit(entered[count]);
	if (owner)
		dmux_drm_owner_put(owner);
	for (i = 0; i < 2; i++) {
		if (scanout[i].fb)
			drm_framebuffer_put(scanout[i].fb);
		if (panel[i])
			drm_connector_put(panel[i]);
		if (endpoint[i])
			drm_handoff_endpoint_put(endpoint[i]);
		if (files[i])
			fput(files[i]);
	}
	mutex_unlock(&binding_lock);
	binding_put(binding);
	return ret;
}

static int observe_native(struct dmux_manual_observation *observation, bool ack)
{
	struct manual_binding *binding;
	struct dmux_manual_observation *pending;
	int ret;

	if (observation->abi != DMUX_MANUAL_ABI ||
	    memchr_inv(observation->reserved, 0, sizeof(observation->reserved)) ||
	    (!ack && observation->flags) ||
	    (ack && observation->flags != DMUX_MANUAL_ADOPTED &&
	     observation->flags != (DMUX_MANUAL_ADOPTED | DMUX_MANUAL_VISIBLE) &&
	     observation->flags != DMUX_MANUAL_NOT_VISIBLE))
		return -EINVAL;
	mutex_lock(&manual_lock);
	ret = authenticate(observation->drm_fd);
	binding = manual_binding;
	if (ret || !binding) {
		if (!ret)
			ret = -ENODEV;
		goto unlock;
	}
	mutex_lock(&binding->lock);
	pending = &binding->pending;
	if (!binding->waiting || binding->acknowledged || binding->rejected) {
		ret = -ENODATA;
	} else if (ack) {
		if (observation->transaction != pending->transaction ||
		    observation->operation != pending->operation ||
		    observation->generation != pending->generation ||
		    observation->stage != pending->stage || observation->route != pending->route) {
			ret = -ESTALE;
		} else {
			binding->rejected = observation->flags == DMUX_MANUAL_NOT_VISIBLE;
			binding->acknowledged = !binding->rejected;
			binding->operator_visible = observation->flags == (DMUX_MANUAL_ADOPTED | DMUX_MANUAL_VISIBLE);
			complete(&binding->observed);
		}
	} else {
		s32 descriptors[2] = { observation->drm_fd[0], observation->drm_fd[1] };

		*observation = *pending;
		memcpy(observation->drm_fd, descriptors, sizeof(descriptors));
	}
	mutex_unlock(&binding->lock);
unlock:
	mutex_unlock(&manual_lock);
	return ret;
}

static int unbind_native(const struct dmux_manual_unbind *request)
{
	struct dmux_phn16_provider *provider;
	int ret;

	if (request->abi != DMUX_MANUAL_ABI || request->reserved)
		return -EINVAL;
	mutex_lock(&binding_lock);
	mutex_lock(&manual_lock);
	ret = authenticate(request->drm_fd);
	provider = manual_provider;
	if (!ret && !manual_binding)
		ret = -ENODEV;
	mutex_unlock(&manual_lock);
	if (!ret)
		ret = dmux_manual_unregister(provider);
	mutex_unlock(&binding_lock);
	return ret;
}

static int native_capabilities(struct dmux_manual_capabilities *caps)
{
    if (caps->abi != DMUX_MANUAL_ABI || caps->reserved || caps->features ||
        memchr_inv(caps->padding, 0, sizeof(caps->padding)))
        return -EINVAL;
    caps->features = DMUX_MANUAL_CAP_SOFTWARE_ADOPTION;
    return 0;
}

static int reauthorize_native(const struct dmux_manual_request *request)
{
	struct dmux_drm_owner *owner;
	struct dmux_phn16_scanout scanout[2] = {};
	struct dmux_snapshot snapshot;
	struct drm_display_mode mode[2];
	struct dmux_phn16_provider *provider;
	int i, ret, entered[2], count = 0;

	if (request->abi != DMUX_MANUAL_ABI || !request->generation ||
	    (request->target != DMUX_MANUAL_INTEL && request->target != DMUX_MANUAL_NVIDIA) ||
	    memchr_inv(request->reserved, 0, sizeof(request->reserved)))
		return -EINVAL;
	mutex_lock(&binding_lock);
	mutex_lock(&manual_lock);
	ret = authenticate(request->drm_fd);
	if (ret)
		goto unlock;
	if (manual_tx) {
		dmux_snapshot(manual_tx, &snapshot);
		if (!snapshot.done || snapshot.pins_held || snapshot.state == DMUX_HELD) {
			ret = -EBUSY;
			goto unlock;
		}
		if (snapshot.generation != request->generation || snapshot.route != request->target) {
			ret = -ESTALE;
			goto unlock;
		}
	}
	provider = manual_provider;
	manual_withdrawing = true;
	mutex_unlock(&manual_lock);
	owner = dmux_drm_owner_create(manual_devices[0], manual_files[0],
				     manual_devices[1], manual_files[1]);
	ret = IS_ERR(owner) ? PTR_ERR(owner) : 0;
	if (ret)
		goto restore;
	for (i = 0; i < 2; i++) {
		if (!drm_dev_enter(manual_devices[i], &entered[i])) {
			ret = -ENODEV;
			goto put_owner;
		}
		count++;
	}
	for (i = 0; i < 2; i++) {
		struct drm_file *file = manual_files[i]->private_data;

		scanout[i].crtc = drm_crtc_find(manual_devices[i], file, request->scanout[i].crtc_id);
		scanout[i].fb = drm_framebuffer_lookup(manual_devices[i], file,
						      request->scanout[i].framebuffer_id);
		if (!scanout[i].crtc || !scanout[i].fb) {
			ret = -ENOENT;
			break;
		}
		ret = drm_handoff_mode_from_user(manual_devices[i], &mode[i], &request->scanout[i].mode);
		if (ret)
			break;
		scanout[i].mode = &mode[i];
	}
	while (count)
		drm_dev_exit(entered[--count]);
	if (!ret)
		ret = dmux_phn16_provider_reauthorize(provider, owner, scanout,
			request->target == DMUX_MANUAL_NVIDIA ? DMUX_B : DMUX_A);
	for (i = 0; i < 2; i++)
		if (scanout[i].fb)
			drm_framebuffer_put(scanout[i].fb);
put_owner:
	while (count)
		drm_dev_exit(entered[--count]);
	dmux_drm_owner_put(owner);
restore:
	mutex_lock(&manual_lock);
	manual_withdrawing = false;
unlock:
	mutex_unlock(&manual_lock);
	mutex_unlock(&binding_lock);
	return ret;
}

static long manual_ioctl(struct file *file, unsigned int command, unsigned long argument)
{
	void __user *user = (void __user *)argument;
	struct dmux_manual_request request;
	struct dmux_manual_bind bind;
	struct dmux_manual_unbind unbind;
	struct dmux_manual_observation observation;
	struct dmux_manual_status status = {};
	struct dmux_snapshot snapshot;
	struct dmux_tx *retired = NULL;
	int ret;

    if (command == DMUX_MANUAL_CAPABILITIES) {
        struct dmux_manual_capabilities caps;
        if (copy_from_user(&caps, user, sizeof(caps)))
            return -EFAULT;
        ret = native_capabilities(&caps);
        if (ret)
            return ret;
        return copy_to_user(user, &caps, sizeof(caps)) ? -EFAULT : 0;
    }
	if (command == DMUX_MANUAL_REAUTHORIZE) {
		if (copy_from_user(&request, user, sizeof(request)))
			return -EFAULT;
		return reauthorize_native(&request);
	}
	if (command == DMUX_MANUAL_BIND) {
		if (copy_from_user(&bind, user, sizeof(bind)))
			return -EFAULT;
		return bind_native(&bind);
	}
	if (command == DMUX_MANUAL_UNBIND) {
		if (copy_from_user(&unbind, user, sizeof(unbind)))
			return -EFAULT;
		return unbind_native(&unbind);
	}
	if (command == DMUX_MANUAL_OBSERVE || command == DMUX_MANUAL_ACK) {
		if (copy_from_user(&observation, user, sizeof(observation)))
			return -EFAULT;
		ret = observe_native(&observation, command == DMUX_MANUAL_ACK);
		if (ret || command == DMUX_MANUAL_ACK)
			return ret;
		return copy_to_user(user, &observation, sizeof(observation)) ? -EFAULT : 0;
	}
	if (command == DMUX_MANUAL_SUBMIT) {
		if (copy_from_user(&request, user, sizeof(request)))
			return -EFAULT;
		mutex_lock(&manual_lock);
		ret = submit(&request, &retired);
		mutex_unlock(&manual_lock);
		if (retired)
			dmux_tx_put(retired);
		return ret;
	}
	if (command != DMUX_MANUAL_STATUS)
		return -ENOTTY;
	if (copy_from_user(&status, user, sizeof(status)))
		return -EFAULT;
	if (status.abi != DMUX_MANUAL_ABI || status.reserved ||
	    memchr_inv(status.padding, 0, sizeof(status.padding)))
		return -EINVAL;
	mutex_lock(&manual_lock);
	ret = authenticate(status.drm_fd);
	if (!ret && !manual_tx)
		ret = -ENODATA;
	if (!ret) {
		dmux_snapshot(manual_tx, &snapshot);
		status = (struct dmux_manual_status) {
			.abi = DMUX_MANUAL_ABI,
			.drm_fd = { status.drm_fd[0], status.drm_fd[1] },
			.transaction = snapshot.transaction, .operation = snapshot.operation,
			.generation = snapshot.generation, .stage = snapshot.stage,
			.state = snapshot.state, .route = snapshot.route,
			.error = snapshot.status, .done = snapshot.done, .pins_held = snapshot.pins_held,
		};
	}
	mutex_unlock(&manual_lock);
	if (ret)
		return ret;
	return copy_to_user(user, &status, sizeof(status)) ? -EFAULT : 0;
}

static const struct file_operations manual_fops = {
	.owner = THIS_MODULE, .unlocked_ioctl = manual_ioctl,
#ifdef CONFIG_COMPAT
	.compat_ioctl = compat_ptr_ioctl,
#endif
};

static struct miscdevice manual_device = {
	.minor = MISC_DYNAMIC_MINOR, .name = "dmux-manual", .fops = &manual_fops,
	/* The exact original DRM file pair is the authority for every ioctl. */
	.mode = 0666,
};

int dmux_manual_register(struct dmux_phn16_provider *provider,
	struct file *intel_file, struct file *nvidia_file)
{
	struct drm_handoff_endpoint *endpoints[2];
	struct drm_device *intel, *nvidia;
	int ret = 0;

	if (!provider || !intel_file || !nvidia_file || intel_file == nvidia_file)
		return -EINVAL;
	endpoints[0] = drm_handoff_endpoint_from_file(intel_file, &intel);
	if (IS_ERR(endpoints[0]))
		return PTR_ERR(endpoints[0]);
	endpoints[1] = drm_handoff_endpoint_from_file(nvidia_file, &nvidia);
	if (IS_ERR(endpoints[1])) {
		ret = PTR_ERR(endpoints[1]);
		goto put_intel;
	}
	if (intel == nvidia || strcmp(intel->driver->name, "i915") ||
	    strcmp(nvidia->driver->name, "nvidia-drm")) {
		ret = -EINVAL;
		goto put_both;
	}
	mutex_lock(&manual_lock);
	if (manual_provider) {
		ret = -EBUSY;
		goto unlock;
	}
	/* The registration itself pins this module until explicit unregister. */
	if (!try_module_get(THIS_MODULE)) {
		ret = -ENODEV;
		goto unlock;
	}
	drm_dev_get(intel);
	drm_dev_get(nvidia);
	get_file(intel_file);
	get_file(nvidia_file);
	manual_devices[0] = intel;
	manual_devices[1] = nvidia;
	manual_files[0] = intel_file;
	manual_files[1] = nvidia_file;
	manual_provider = provider;
unlock:
	mutex_unlock(&manual_lock);
put_both:
	drm_handoff_endpoint_put(endpoints[1]);
put_intel:
	drm_handoff_endpoint_put(endpoints[0]);
	return ret;
}
EXPORT_SYMBOL_GPL(dmux_manual_register);

int dmux_manual_unregister(struct dmux_phn16_provider *provider)
{
	struct file *files[2];
	struct drm_device *devices[2];
	struct dmux_tx *tx;
	struct manual_binding *binding;
	int ret;

	mutex_lock(&manual_lock);
	if (!provider || manual_provider != provider || manual_withdrawing) {
		mutex_unlock(&manual_lock);
		return -EINVAL;
	}
	manual_withdrawing = true;
	mutex_unlock(&manual_lock);
	ret = dmux_phn16_provider_destroy(provider);
	mutex_lock(&manual_lock);
	if (ret) {
		manual_withdrawing = false;
		mutex_unlock(&manual_lock);
		return ret;
	}
	memcpy(files, manual_files, sizeof(files));
	memcpy(devices, manual_devices, sizeof(devices));
	tx = manual_tx;
	binding = manual_binding;
	manual_binding = NULL;
	manual_provider = NULL;
	manual_tx = NULL;
	manual_withdrawing = false;
	memset(manual_files, 0, sizeof(manual_files));
	memset(manual_devices, 0, sizeof(manual_devices));
	mutex_unlock(&manual_lock);
	if (tx)
		dmux_tx_put(tx);
	fput(files[1]);
	fput(files[0]);
	drm_dev_put(devices[1]);
	drm_dev_put(devices[0]);
	if (binding)
		binding_put(binding);
	module_put(THIS_MODULE);
	return 0;
}
EXPORT_SYMBOL_GPL(dmux_manual_unregister);

#ifndef DMUX_MANUAL_TEST
module_misc_device(manual_device);
#endif
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Experimental DRM manual handoff control");
