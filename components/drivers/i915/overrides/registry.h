/* SPDX-License-Identifier: MIT */
#ifndef OPTIMUS_DISPLAY_HANDOFF_H
#define OPTIMUS_DISPLAY_HANDOFF_H

#include <linux/err.h>
#include <linux/types.h>

#ifdef OPTIMUS_HAS_ATOMIC_COMMIT
#define optimus_atomic_commit drm_atomic_commit
#else
#define optimus_atomic_commit drm_atomic_state
#endif
struct optimus_atomic_commit;
struct drm_connector;
struct drm_device;
struct drm_display_mode;
struct drm_mode_modeinfo;
struct drm_framebuffer;
struct drm_crtc_commit;
struct file;
struct module;
struct optimus_handoff_endpoint;

/* Driver invokes this guard only at state publication, with its modeset
 * locks held. enter must not wait. A successful enter requires one leave.
 */
struct optimus_handoff_admission {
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
enum optimus_aux_action {
	OPTIMUS_AUX_HOLD,
	OPTIMUS_AUX_TRY_RELEASE,
	OPTIMUS_AUX_RELEASE,
};
#define OPTIMUS_HANDOFF_ABI 1
struct optimus_handoff_endpoint_ops {
	u32 abi_version;
	struct module *owner;
	/* Read driver-owned epoch with dev->master_mutex held. */
	int (*authority_epoch)(struct drm_device *dev, u64 *epoch);
	int (*pin)(struct drm_device *dev, struct file *file, u64 master_epoch,
		   struct drm_framebuffer *fb, void **out);
	void (*unpin)(void *pin);
	/* One means confirmed PSR exit for this exact completed commit. */
	int (*psr_exit)(void *pin, const struct drm_crtc_commit *commit);
	/* HOLD/TRY_RELEASE must not sleep behind another transfer. */
	int (*aux)(void *pin, struct drm_connector *panel, const void *owner,
		   enum optimus_aux_action action);
};

/* Synchronous submission of a prepared commit. -ENOTRECOVERABLE can
 * report a published state with unknown hardware outcome. Kept separate from the pin-only ops
 * layout so existing pin-only callers need not supply a larger table.
 */
typedef int (*optimus_handoff_commit_fn)(void *pin, struct optimus_atomic_commit *state,
	const struct optimus_handoff_admission *admission);

/* Called with paired source/authority admission held. The provider supplies
 * verified panel identity and AUX ownership. Zero means RM acceptance.
 * -ENOTRECOVERABLE means the submission outcome is unknown.
 */
typedef int (*optimus_handoff_switch_fn)(void *pin, struct drm_connector *panel,
	u32 display, bool discrete, u32 *rm_status);

/* A successful read reports one known route. Unknown or withdrawn routes
 * return an error, and callers must not enable a destination on error.
 */
typedef int (*optimus_handoff_route_fn)(void *pin, struct drm_connector *panel,
	u32 display, bool *discrete);

/* Identity and route must refer to the same live display observation. */
struct optimus_handoff_panel_state {
	u32 acpi_id;
	bool discrete;
};
typedef int (*optimus_handoff_identity_fn)(void *pin, struct drm_connector *panel,
	u32 display, struct optimus_handoff_panel_state *out);

typedef int (*optimus_handoff_phase_fn)(void *pin, struct drm_connector *panel,
	u32 display, bool discrete, bool post, u32 *rm_status);

/* Driver owns one registration reference, without self-pinning its module.
 * Publish only after its resources are initialized. Unregister once before
 * private teardown. It removes discovery immediately and never waits for PM
 * callbacks. The driver's own lifetime gate must drain retained reservations.
 */
struct optimus_handoff_endpoint *optimus_handoff_endpoint_register(struct drm_device *dev,
					const struct optimus_handoff_endpoint_ops *ops);
struct optimus_handoff_endpoint *optimus_handoff_endpoint_register_commit(struct drm_device *dev,
	const struct optimus_handoff_endpoint_ops *ops, optimus_handoff_commit_fn commit);
struct optimus_handoff_endpoint *optimus_handoff_endpoint_register_switch(struct drm_device *dev,
	const struct optimus_handoff_endpoint_ops *ops, optimus_handoff_commit_fn commit,
	optimus_handoff_switch_fn submit_switch);
struct optimus_handoff_endpoint *optimus_handoff_endpoint_register_mux(struct drm_device *dev,
	const struct optimus_handoff_endpoint_ops *ops, optimus_handoff_commit_fn commit,
	optimus_handoff_switch_fn submit_switch, optimus_handoff_route_fn read_route);
struct optimus_handoff_endpoint *optimus_handoff_endpoint_register_panel(struct drm_device *dev,
	const struct optimus_handoff_endpoint_ops *ops, optimus_handoff_commit_fn commit,
	optimus_handoff_switch_fn submit_switch, optimus_handoff_route_fn read_route,
	optimus_handoff_identity_fn read_identity);
struct optimus_handoff_endpoint *optimus_handoff_endpoint_register_phases(struct drm_device *dev,
	const struct optimus_handoff_endpoint_ops *ops, optimus_handoff_commit_fn commit,
	optimus_handoff_switch_fn submit_switch, optimus_handoff_route_fn read_route,
	optimus_handoff_identity_fn read_identity, optimus_handoff_phase_fn run_phase);
int optimus_handoff_endpoint_run_phase(struct optimus_handoff_endpoint *, void *pin,
	struct drm_connector *panel, u32 display, bool discrete, bool post, u32 *rm_status);
int optimus_handoff_endpoint_read_identity(struct optimus_handoff_endpoint *, void *pin,
	struct drm_connector *panel, u32 display, struct optimus_handoff_panel_state *out);
int optimus_handoff_endpoint_read_route(struct optimus_handoff_endpoint *endpoint, void *pin,
	struct drm_connector *panel, u32 display, bool *discrete);
int optimus_handoff_endpoint_switch(struct optimus_handoff_endpoint *endpoint, void *pin,
	struct drm_connector *panel, u32 display, bool discrete, u32 *rm_status);
void optimus_handoff_endpoint_unregister(struct optimus_handoff_endpoint *endpoint);
/* Each successful lookup owns a DRM-allocation and driver-module lifetime.
 * Keep that reference through unpin, including after unregister. An old
 * endpoint never becomes available when the same device is registered again.
 */
struct optimus_handoff_endpoint *optimus_handoff_endpoint_lookup(struct drm_device *dev);
/* Caller holds a file reference. Success owns an endpoint/module ref and
 * returns its borrowed DRM device. Device is valid until endpoint_put.
 * Master authority still requires dmux_drm_owner_create and per-step checks.
 */
struct optimus_handoff_endpoint *optimus_handoff_endpoint_from_file(struct file *,
	struct drm_device **device);
void optimus_handoff_endpoint_put(struct optimus_handoff_endpoint *endpoint);
bool optimus_handoff_endpoint_available(struct optimus_handoff_endpoint *endpoint);
int optimus_handoff_endpoint_pin(struct optimus_handoff_endpoint *endpoint,
	struct file *file, u64 master_epoch, struct drm_framebuffer *fb, void **out);
int optimus_handoff_endpoint_commit(struct optimus_handoff_endpoint *endpoint, void *pin,
	struct optimus_atomic_commit *state, const struct optimus_handoff_admission *admission);
void optimus_handoff_endpoint_unpin(struct optimus_handoff_endpoint *endpoint, void *pin);

int optimus_handoff_endpoint_psr(struct optimus_handoff_endpoint *endpoint,
	void *pin, const struct drm_crtc_commit *commit);
int optimus_handoff_endpoint_aux(struct optimus_handoff_endpoint *endpoint,
	void *pin, struct drm_connector *panel, const void *owner, enum optimus_aux_action action);

/* Process context; caller holds master_mutex and an endpoint reference. */
int optimus_handoff_endpoint_epoch(struct optimus_handoff_endpoint *endpoint,
	u64 *epoch);

/* Convert a copied userspace mode using DRM core's complete validation.
 * Caller holds a live device reference and unplug protection.
 */
int optimus_handoff_mode_from_user(struct drm_device *dev,
	struct drm_display_mode *mode, const struct drm_mode_modeinfo *user_mode);

#endif
