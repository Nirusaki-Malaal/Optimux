/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef OPTIMUS_PRIVATE_AUTHORITY_H
#define OPTIMUS_PRIVATE_AUTHORITY_H

#include <linux/errno.h>
#include <linux/limits.h>
#include <drm/drm_device.h>

struct optimus_authority {
	struct drm_device *dev;
	u64 epoch;
	bool online;
};

/* State belongs to the driver's device object. Callers hold master_mutex. */
static inline int optimus_authority_init(struct optimus_authority *a,
					 struct drm_device *dev)
{
	lockdep_assert_held(&dev->master_mutex);
	if (a->dev)
		return -EALREADY;
	a->dev = dev;
	a->epoch = 1;
	a->online = true;
	return 0;
}

static inline void optimus_authority_changed(struct optimus_authority *a)
{
	lockdep_assert_held(&a->dev->master_mutex);
	if (a->online && a->epoch != U64_MAX)
		a->epoch++;
}

static inline int optimus_authority_read(struct optimus_authority *a, u64 *value)
{
	lockdep_assert_held(&a->dev->master_mutex);
	if (!a->online)
		return -ENODEV;
	if (a->epoch == U64_MAX)
		return -EOVERFLOW;
	*value = a->epoch;
	return 0;
}

static inline int optimus_authority_validate(struct optimus_authority *a, u64 old)
{
	u64 observed;
	int ret = optimus_authority_read(a, &observed);
	return ret ? ret : observed == old ? 0 : -ESTALE;
}

static inline void optimus_authority_retire(struct optimus_authority *a)
{
	lockdep_assert_held(&a->dev->master_mutex);
	optimus_authority_changed(a);
	a->online = false;
}
#endif
