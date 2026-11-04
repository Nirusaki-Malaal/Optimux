// SPDX-License-Identifier: GPL-2.0-only
#include <linux/module.h>
#include <linux/platform_device.h>
#include <drm/drm_drv.h>
#include <drm/drm_file.h>
#include <drm/drm_ioctl.h>
#include <drm/drm_mode_config.h>
#include "authority.h"
#include "registry.h"

static struct platform_device *platform;
static struct drm_device *device;
static struct optimus_authority authority;
static struct optimus_handoff_endpoint *endpoint;
static DEFINE_MUTEX(status_lock);
static struct drm_master *first_master;
static u64 first_epoch;
static bool captured, aba_seen, registry_tested, file_tested;

static void master_set(struct drm_device *dev, struct drm_file *file, bool opened)
{
	optimus_authority_changed(&authority);
	if (!captured) {
		first_master = file->master;
		optimus_authority_read(&authority, &first_epoch);
		captured = true;
	} else if (file->master == first_master) {
		aba_seen = true;
	}
}

static void master_drop(struct drm_device *dev, struct drm_file *file)
{
	optimus_authority_changed(&authority);
}

static int epoch_read(struct drm_device *dev, u64 *epoch)
{
	return optimus_authority_read(&authority, epoch);
}

static int pin_unsupported(struct drm_device *dev, struct file *file, u64 epoch,
	struct drm_framebuffer *fb, void **pin)
{
	return -EOPNOTSUPP;
}

static void unpin_unused(void *pin) {}

static const struct optimus_handoff_endpoint_ops endpoint_ops = {
	.abi_version = OPTIMUS_HANDOFF_ABI,
	.owner = THIS_MODULE,
	.authority_epoch = epoch_read,
	.pin = pin_unsupported,
	.unpin = unpin_unused,
};

static int status_get(char *buf, const struct kernel_param *param)
{
	u64 epoch = 0;
	int valid, ret;
	mutex_lock(&status_lock);
	if (!device) {
		ret = -ENODEV;
		goto done;
	}
	mutex_lock(&device->master_mutex);
	ret = optimus_handoff_endpoint_epoch(endpoint, &epoch);
	valid = captured && !optimus_authority_validate(&authority, first_epoch);
	if (!ret)
		ret = scnprintf(buf, PAGE_SIZE, "%llu %d %d %d %d\n",
			epoch, valid, aba_seen, registry_tested, file_tested);
	mutex_unlock(&device->master_mutex);
done:
	mutex_unlock(&status_lock);
	return ret;
}
static const struct kernel_param_ops status_ops = { .get = status_get };
module_param_cb(status, &status_ops, NULL, 0444);

static long probe_ioctl(struct file *file, unsigned int cmd, unsigned long arg)
{
	struct drm_device *found;
	struct optimus_handoff_endpoint *ep;

	ep = optimus_handoff_endpoint_from_file(file, &found);
	if (IS_ERR(ep))
		return PTR_ERR(ep);
	if (ep != endpoint || found != device) {
		optimus_handoff_endpoint_put(ep);
		return -ESTALE;
	}
	file_tested = true;
	optimus_handoff_endpoint_put(ep);
	return drm_ioctl(file, cmd, arg);
}

static const struct file_operations file_ops = {
	.owner = THIS_MODULE,
#ifdef FOP_UNSIGNED_OFFSET
	.fop_flags = FOP_UNSIGNED_OFFSET,
#endif
	.open = drm_open,
	.release = drm_release,
	.unlocked_ioctl = probe_ioctl,
	.poll = drm_poll,
	.read = drm_read,
	.llseek = noop_llseek,
};
static const struct drm_driver driver = {
	.fops = &file_ops,
	.driver_features = DRIVER_MODESET,
	.name = "optimus-auth-probe",
	.desc = "Stock DRM callback test, no display hardware",
	.major = 1,
	.master_set = master_set,
	.master_drop = master_drop,
};

static int registry_test(void)
{
	struct optimus_handoff_endpoint *old, *duplicate;
	struct optimus_handoff_endpoint_ops invalid = endpoint_ops;
	int ret = -EPROTO;

	invalid.abi_version++;
	duplicate = optimus_handoff_endpoint_register(device, &invalid);
	if (!IS_ERR(duplicate)) {
		optimus_handoff_endpoint_unregister(duplicate);
		return -EPROTO;
	}
	if (PTR_ERR(duplicate) != -EINVAL)
		return -EPROTO;
	endpoint = optimus_handoff_endpoint_register(device, &endpoint_ops);
	if (IS_ERR(endpoint)) {
		ret = PTR_ERR(endpoint);
		endpoint = NULL;
		return ret;
	}
	old = optimus_handoff_endpoint_lookup(device);
	if (IS_ERR(old))
		return PTR_ERR(old);
	duplicate = optimus_handoff_endpoint_register(device, &endpoint_ops);
	if (!IS_ERR(duplicate)) {
		optimus_handoff_endpoint_unregister(duplicate);
		goto put;
	}
	if (PTR_ERR(duplicate) != -EEXIST)
		goto put;
	optimus_handoff_endpoint_unregister(endpoint);
	endpoint = NULL;
	if (optimus_handoff_endpoint_available(old))
		goto put;
	duplicate = optimus_handoff_endpoint_lookup(device);
	if (!IS_ERR(duplicate)) {
		optimus_handoff_endpoint_put(duplicate);
		goto put;
	}
	if (PTR_ERR(duplicate) != -ENODEV)
		goto put;
	endpoint = optimus_handoff_endpoint_register(device, &endpoint_ops);
	if (IS_ERR(endpoint)) {
		ret = PTR_ERR(endpoint);
		endpoint = NULL;
		goto put;
	}
	if (endpoint != old && !optimus_handoff_endpoint_available(old)) {
		registry_tested = true;
		ret = 0;
	}
put:
	optimus_handoff_endpoint_put(old);
	return ret;
}

static int __init probe_init(void)
{
	int ret;
	mutex_lock(&status_lock);
	platform = platform_device_register_simple("optimus-auth-probe", -1, NULL, 0);
	if (IS_ERR(platform)) {
		ret = PTR_ERR(platform);
		goto unlock;
	}
	device = drm_dev_alloc(&driver, &platform->dev);
	if (IS_ERR(device)) {
		ret = PTR_ERR(device);
		device = NULL;
		goto unregister_platform;
	}
	ret = drmm_mode_config_init(device);
	if (ret)
		goto put_device;
	mutex_lock(&device->master_mutex);
	ret = optimus_authority_init(&authority, device);
	mutex_unlock(&device->master_mutex);
	if (!ret)
		ret = registry_test();
	if (!ret)
		ret = drm_dev_register(device, 0);
	if (!ret)
		goto unlock;
	if (endpoint) {
		optimus_handoff_endpoint_unregister(endpoint);
		endpoint = NULL;
	}
put_device:
	drm_dev_put(device);
	device = NULL;
unregister_platform:
	platform_device_unregister(platform);
unlock:
	mutex_unlock(&status_lock);
	return ret;
}

static void __exit probe_exit(void)
{
	mutex_lock(&status_lock);
	drm_dev_unregister(device);
	optimus_handoff_endpoint_unregister(endpoint);
	endpoint = NULL;
	mutex_lock(&device->master_mutex);
	optimus_authority_retire(&authority);
	mutex_unlock(&device->master_mutex);
	drm_dev_put(device);
	device = NULL;
	platform_device_unregister(platform);
	mutex_unlock(&status_lock);
}
module_init(probe_init);
module_exit(probe_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("No-hardware stock DRM authority and external registry probe");
