/* SPDX-License-Identifier: MIT */
#ifndef __I915_HANDOFF_H__
#define __I915_HANDOFF_H__

#include <linux/completion.h>
#include <linux/mutex.h>
#include <linux/types.h>
#include "authority.h"

struct drm_device;
struct drm_framebuffer;
struct drm_i915_private;
struct file;
struct drm_file;
struct i915_handoff_pin;
struct drm_handoff_endpoint;

/* Embedded lifetime gate, initialized before DRM publication. This is not a
 * hardware capability or a userspace interface. Removal closes admission and
 * drains before runtime PM or display teardown. System prepare refuses active
 * borrowers rather than waiting for a potentially frozen completion worker.
 */
struct i915_handoff_gate {
	struct optimus_authority authority;
	/* Protects admission, generation, borrower count and drained rearming. */
	struct mutex lock;
	struct completion drained;
	u64 generation;
	unsigned int borrowers;
	bool blocked, retiring;
	struct drm_handoff_endpoint *endpoint;
};

void i915_handoff_master_set(struct drm_device *, struct drm_file *, bool);
void i915_handoff_master_drop(struct drm_device *, struct drm_file *);
void i915_handoff_init(struct drm_i915_private *i915);
void i915_handoff_retire(struct drm_i915_private *i915);
int i915_handoff_suspend_prepare(struct drm_i915_private *i915);
void i915_handoff_resume_complete(struct drm_i915_private *i915);
bool i915_handoff_is_device(struct drm_device *dev);
int i915_handoff_publish(struct drm_i915_private *i915);

/* Process context, no caller locks. Caller owns live input references and
 * pins the callback module. Epoch is captured by the paired DRM guard.
 * These reservations prevent removal, not GPU reset or hardware mutation.
 */
int i915_handoff_pin_get(struct drm_device *dev, struct file *file, u64 master_epoch,
			 struct drm_framebuffer *fb, struct i915_handoff_pin **out);
void i915_handoff_pin_put(struct i915_handoff_pin *pin);

#endif
