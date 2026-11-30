// SPDX-License-Identifier: GPL-2.0-only
#include <linux/file.h>
#include <linux/module.h>
#include <linux/platform_device.h>
#include <drm/drm_drv.h>
#include <drm/drm_file.h>
#include <drm/drm_ioctl.h>
#include <drm/drm_mode_config.h>
#include "authority.h"
#include "registry.h"
#include "../core/dmux_drm.h"

struct probe_device {
	struct platform_device *platform;
	struct drm_device *dev;
	struct optimus_authority authority;
	struct optimus_handoff_endpoint *endpoint;
	bool registered;
};
static struct probe_device devices[2];
static bool passed;
module_param(passed, bool, 0444);

static void master_set(struct drm_device *dev, struct drm_file *file, bool opened)
{
	struct probe_device *p = dev->dev_private;
	optimus_authority_changed(&p->authority);
}
static void master_drop(struct drm_device *dev, struct drm_file *file)
{
	struct probe_device *p = dev->dev_private;
	optimus_authority_changed(&p->authority);
}
static int epoch_read(struct drm_device *dev, u64 *epoch)
{
	struct probe_device *p = dev->dev_private;
	return optimus_authority_read(&p->authority, epoch);
}
static int pin_unsupported(struct drm_device *dev, struct file *file, u64 epoch,
	struct drm_framebuffer *fb, void **pin)
{
	return -EOPNOTSUPP;
}
static void unpin_unused(void *pin) {}
static const struct optimus_handoff_endpoint_ops ops = {
	.abi_version = OPTIMUS_HANDOFF_ABI, .owner = THIS_MODULE,
	.authority_epoch = epoch_read, .pin = pin_unsupported, .unpin = unpin_unused,
};
static const struct file_operations fops = {
	.owner = THIS_MODULE,
#ifdef FOP_UNSIGNED_OFFSET
	.fop_flags = FOP_UNSIGNED_OFFSET,
#endif
	.open = drm_open, .release = drm_release, .unlocked_ioctl = drm_ioctl,
	.poll = drm_poll, .read = drm_read, .llseek = noop_llseek,
};
static const struct drm_driver driver = {
	.fops = &fops, .driver_features = DRIVER_MODESET,
	.name = "optimus-pair-probe", .desc = "No-hardware paired authority test",
	.major = 1, .master_set = master_set, .master_drop = master_drop,
};

static int check_pair(void)
{
	struct file *files[2] = {};
	struct dmux_drm_owner *owner = NULL, *fresh = NULL;
	struct dmux_drm_guard guard = {};
	int i, ret = -EPROTO;
	char path[64];

	for (i = 0; i < 2; i++) {
		snprintf(path, sizeof(path), "/dev/dri/card%d", devices[i].dev->primary->index);
		files[i] = filp_open(path, O_RDWR, 0);
		if (IS_ERR(files[i])) {
			ret = PTR_ERR(files[i]); files[i] = NULL;
			goto done;
		}
	}
	owner = dmux_drm_owner_create(devices[0].dev, files[0], devices[1].dev, files[1]);
	if (IS_ERR(owner)) { ret = PTR_ERR(owner); owner = NULL; goto done; }
	ret = dmux_drm_begin(owner, &guard);
	if (ret) goto done;
	dmux_drm_end(&guard);
	ret = files[0]->f_op->unlocked_ioctl(files[0], DRM_IOCTL_DROP_MASTER, 0);
	if (ret) goto done;
	ret = dmux_drm_begin(owner, &guard);
	if (ret != -EACCES) { ret = -EPROTO; goto done; }
	ret = files[0]->f_op->unlocked_ioctl(files[0], DRM_IOCTL_SET_MASTER, 0);
	if (ret) goto done;
	ret = dmux_drm_begin(owner, &guard);
	if (ret != -EACCES) { ret = -EPROTO; goto done; }
	fresh = dmux_drm_owner_create(devices[0].dev, files[0], devices[1].dev, files[1]);
	if (IS_ERR(fresh)) { ret = PTR_ERR(fresh); fresh = NULL; goto done; }
	ret = dmux_drm_begin(fresh, &guard);
	if (ret) goto done;
	dmux_drm_end(&guard);
	/* An old endpoint must stay revoked after the same device republishes. */
	optimus_handoff_endpoint_unregister(devices[0].endpoint);
	devices[0].endpoint = optimus_handoff_endpoint_register(devices[0].dev, &ops);
	if (IS_ERR(devices[0].endpoint)) {
		ret = PTR_ERR(devices[0].endpoint); devices[0].endpoint = NULL; goto done;
	}
	ret = dmux_drm_begin(fresh, &guard);
	if (ret != -ENODEV) { ret = -EPROTO; goto done; }
	ret = 0;
done:
	dmux_drm_end(&guard);
	if (fresh) dmux_drm_owner_put(fresh);
	if (owner) dmux_drm_owner_put(owner);
	for (i = 0; i < 2; i++)
		if (files[i]) filp_close(files[i], NULL);
	return ret;
}

static void cleanup(void)
{
	int i;
	for (i = 1; i >= 0; i--) {
		if (!devices[i].dev) {
			if (devices[i].platform) platform_device_unregister(devices[i].platform);
			continue;
		}
		if (devices[i].endpoint)
			optimus_handoff_endpoint_unregister(devices[i].endpoint);
		if (devices[i].registered)
			drm_dev_unregister(devices[i].dev);
		drm_dev_put(devices[i].dev);
		devices[i].dev = NULL;
		platform_device_unregister(devices[i].platform);
	}
}
static int __init probe_init(void)
{
	int i, ret;
	for (i = 0; i < 2; i++) {
		struct probe_device *p = &devices[i];
		p->platform = platform_device_register_simple("optimus-pair-probe", i, NULL, 0);
		if (IS_ERR(p->platform)) { ret = PTR_ERR(p->platform); p->platform = NULL; goto fail; }
		p->dev = drm_dev_alloc(&driver, &p->platform->dev);
		if (IS_ERR(p->dev)) { ret = PTR_ERR(p->dev); p->dev = NULL; goto fail; }
		p->dev->dev_private = p;
		ret = drmm_mode_config_init(p->dev);
		if (ret) goto fail;
		mutex_lock(&p->dev->master_mutex);
		ret = optimus_authority_init(&p->authority, p->dev);
		mutex_unlock(&p->dev->master_mutex);
		if (ret) goto fail;
		p->endpoint = optimus_handoff_endpoint_register(p->dev, &ops);
		if (IS_ERR(p->endpoint)) { ret = PTR_ERR(p->endpoint); p->endpoint = NULL; goto fail; }
		ret = drm_dev_register(p->dev, 0);
		if (ret) goto fail;
		p->registered = true;
	}
	ret = check_pair();
	if (ret) goto fail;
	passed = true;
	pr_info("STOCK_PAIR_PROBE=pass stale-master-and-endpoint-rejected\n");
	return 0;
fail:
	pr_err("STOCK_PAIR_PROBE=fail error=%d\n", ret);
	cleanup();
	return ret;
}
static void __exit probe_exit(void) { cleanup(); }
module_init(probe_init);
module_exit(probe_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Virtual DRM pair test for the stock-kernel coordinator port");
