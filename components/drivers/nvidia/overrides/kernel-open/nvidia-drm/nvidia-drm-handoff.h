/* SPDX-License-Identifier: MIT */
#ifndef __NVIDIA_DRM_HANDOFF_H__
#define __NVIDIA_DRM_HANDOFF_H__
#include <linux/types.h>
struct drm_device;
struct drm_framebuffer;
struct file;
struct nv_drm_handoff_pin;
struct nv_drm_device;
/* Internal resource reservation, not a userspace ABI or authority to switch.
 * Process context. Input file/device/framebuffer references are live and owned
 * by the request. The request owner pins the supplying module and keeps its
 * authority/file references until put returns. master_epoch is captured from
 * the paired DRM authority guard. No caller locks may be held across get/put:
 * PM resume and framebuffer destruction may sleep or invoke driver callbacks.
 * Stock kernels without DRM authority epochs return EOPNOTSUPP.
 */
int nv_drm_handoff_pin_get(struct drm_device *dev, struct file *file,
                          u64 master_epoch, struct drm_framebuffer *fb,
                          struct nv_drm_handoff_pin **out);
void nv_drm_handoff_pin_put(struct nv_drm_handoff_pin *pin);
bool nv_drm_handoff_pin_retiring(struct nv_drm_handoff_pin *pin);
int nv_drm_handoff_publish(struct nv_drm_device *nv_dev);
void nv_drm_handoff_unpublish(struct nv_drm_device *nv_dev);
#endif
