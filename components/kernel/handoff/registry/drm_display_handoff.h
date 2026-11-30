/* SPDX-License-Identifier: MIT */
#ifndef __DRM_DISPLAY_HANDOFF_H__
#define __DRM_DISPLAY_HANDOFF_H__

#include <linux/err.h>
#include <linux/types.h>

struct drm_atomic_commit;
struct drm_connector;
struct drm_device;
struct drm_display_mode;
struct drm_mode_modeinfo;
struct drm_framebuffer;
struct file;
struct module;
struct drm_handoff_endpoint;

/* Driver invokes this guard only at state publication, with its modeset
 * locks held. enter must not wait. A successful enter requires one leave.
 */
struct drm_handoff_admission {
	int (*enter)(void *data);
	void (*leave)(void *data);
	void *data;
};

/* Internal reservation callbacks, not a switching UAPI or capability claim.
 * No caller locks are held. Callback code is module-pinned by each lookup.
 * pin must independently validate authority and driver lifecycle across PM
 * sleeps, and use only the held DRM allocation until private lifetime is
 * reserved. An admitted callback may run after unpublication. No raw private
 * callback-data pointer is retained here. A pin cannot mutate display routes.
 * Return a non-NULL reservation only on success; unwind failures completely.
 */
struct drm_handoff_endpoint_ops {
	struct module *owner;
	int (*pin)(struct drm_device *dev, struct file *file, u64 master_epoch,
		   struct drm_framebuffer *fb, void **out);
	void (*unpin)(void *pin);
};

/* Synchronous submission of a prepared commit. -ENOTRECOVERABLE can
 * report a published state with unknown hardware outcome. Kept separate from the pin-only ops
 * layout so existing pin-only callers need not supply a larger table.
 */
typedef int (*drm_handoff_commit_fn)(void *pin, struct drm_atomic_commit *state,
	const struct drm_handoff_admission *admission);

/* Called with paired source/authority admission held. The provider supplies
 * verified panel identity and AUX ownership. Zero means RM acceptance.
 * -ENOTRECOVERABLE means the submission outcome is unknown.
 */
typedef int (*drm_handoff_switch_fn)(void *pin, struct drm_connector *panel,
	u32 display, bool discrete, u32 *rm_status);

/* A successful read reports one known route. Unknown or withdrawn routes
 * return an error, and callers must not enable a destination on error.
 */
typedef int (*drm_handoff_route_fn)(void *pin, struct drm_connector *panel,
	u32 display, bool *discrete);

/* Identity and route must refer to the same live display observation. */
struct drm_handoff_panel_state {
	u32 acpi_id;
	bool discrete;
};
typedef int (*drm_handoff_identity_fn)(void *pin, struct drm_connector *panel,
	u32 display, struct drm_handoff_panel_state *out);

typedef int (*drm_handoff_phase_fn)(void *pin, struct drm_connector *panel,
	u32 display, bool discrete, bool post, u32 *rm_status);

#if IS_ENABLED(CONFIG_DRM_DMUX_AUTH_EPOCH)
/* Driver owns one registration reference, without self-pinning its module.
 * Publish only after its resources are initialized. Unregister once before
 * private teardown. It removes discovery immediately and never waits for PM
 * callbacks. The driver's own lifetime gate must drain retained reservations.
 */
struct drm_handoff_endpoint *drm_handoff_endpoint_register(struct drm_device *dev,
					const struct drm_handoff_endpoint_ops *ops);
struct drm_handoff_endpoint *drm_handoff_endpoint_register_commit(struct drm_device *dev,
	const struct drm_handoff_endpoint_ops *ops, drm_handoff_commit_fn commit);
struct drm_handoff_endpoint *drm_handoff_endpoint_register_switch(struct drm_device *dev,
	const struct drm_handoff_endpoint_ops *ops, drm_handoff_commit_fn commit,
	drm_handoff_switch_fn submit_switch);
struct drm_handoff_endpoint *drm_handoff_endpoint_register_mux(struct drm_device *dev,
	const struct drm_handoff_endpoint_ops *ops, drm_handoff_commit_fn commit,
	drm_handoff_switch_fn submit_switch, drm_handoff_route_fn read_route);
struct drm_handoff_endpoint *drm_handoff_endpoint_register_panel(struct drm_device *dev,
	const struct drm_handoff_endpoint_ops *ops, drm_handoff_commit_fn commit,
	drm_handoff_switch_fn submit_switch, drm_handoff_route_fn read_route,
	drm_handoff_identity_fn read_identity);
struct drm_handoff_endpoint *drm_handoff_endpoint_register_phases(struct drm_device *dev,
	const struct drm_handoff_endpoint_ops *ops, drm_handoff_commit_fn commit,
	drm_handoff_switch_fn submit_switch, drm_handoff_route_fn read_route,
	drm_handoff_identity_fn read_identity, drm_handoff_phase_fn run_phase);
int drm_handoff_endpoint_run_phase(struct drm_handoff_endpoint *, void *pin,
	struct drm_connector *panel, u32 display, bool discrete, bool post, u32 *rm_status);
int drm_handoff_endpoint_read_identity(struct drm_handoff_endpoint *, void *pin,
	struct drm_connector *panel, u32 display, struct drm_handoff_panel_state *out);
int drm_handoff_endpoint_read_route(struct drm_handoff_endpoint *endpoint, void *pin,
	struct drm_connector *panel, u32 display, bool *discrete);
int drm_handoff_endpoint_switch(struct drm_handoff_endpoint *endpoint, void *pin,
	struct drm_connector *panel, u32 display, bool discrete, u32 *rm_status);
void drm_handoff_endpoint_unregister(struct drm_handoff_endpoint *endpoint);
/* Each successful lookup owns a DRM-allocation and driver-module lifetime.
 * Keep that reference through unpin, including after unregister. An old
 * endpoint never becomes available when the same device is registered again.
 */
struct drm_handoff_endpoint *drm_handoff_endpoint_lookup(struct drm_device *dev);
/* Caller holds a file reference. Success owns an endpoint/module ref and
 * returns its borrowed DRM device. Device is valid until endpoint_put.
 * Master authority still requires dmux_drm_owner_create and per-step checks.
 */
struct drm_handoff_endpoint *drm_handoff_endpoint_from_file(struct file *,
	struct drm_device **device);
void drm_handoff_endpoint_put(struct drm_handoff_endpoint *endpoint);
bool drm_handoff_endpoint_available(struct drm_handoff_endpoint *endpoint);
int drm_handoff_endpoint_pin(struct drm_handoff_endpoint *endpoint,
	struct file *file, u64 master_epoch, struct drm_framebuffer *fb, void **out);
int drm_handoff_endpoint_commit(struct drm_handoff_endpoint *endpoint, void *pin,
	struct drm_atomic_commit *state, const struct drm_handoff_admission *admission);
void drm_handoff_endpoint_unpin(struct drm_handoff_endpoint *endpoint, void *pin);
#endif

/* Convert a copied userspace mode using DRM core's complete validation.
 * Caller holds a live device reference and unplug protection.
 */
int drm_handoff_mode_from_user(struct drm_device *dev,
	struct drm_display_mode *mode, const struct drm_mode_modeinfo *user_mode);

#endif
