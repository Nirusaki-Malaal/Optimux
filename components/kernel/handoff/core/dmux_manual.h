/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef DMUX_MANUAL_H
#define DMUX_MANUAL_H

struct dmux_phn16_provider;
struct drm_device;
struct file;

/*
 * The integration transfers provider ownership on success. It keeps CRTC
 * allocations and connector registrations valid through unregister.
 * Files must be the same validated master files used to create provider.
 * Calls are serialized against platform teardown by the integration.
 * Unregister returns EBUSY while any operation or AUX hold prevents provider
 * destruction. On failure the registered provider and file references live on.
 */
int dmux_manual_register(struct dmux_phn16_provider *,
	struct file *intel_file, struct file *nvidia_file);
int dmux_manual_unregister(struct dmux_phn16_provider *);

#endif
