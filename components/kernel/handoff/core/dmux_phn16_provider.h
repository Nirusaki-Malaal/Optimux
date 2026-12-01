/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef DMUX_PHN16_PROVIDER_H
#define DMUX_PHN16_PROVIDER_H

#include "dmux_core.h"
#include "dmux_drm.h"

struct dmux_phn16_provider;
struct dmux_phn16_scanout {
	struct drm_crtc *crtc;
	struct drm_framebuffer *fb;
	const struct drm_display_mode *mode;
};

/*
 * Caller supplies the hardware-specific PRESENT and ABORT stages
 * and a side-effect-free validation callback. Both hardware stages must
 * satisfy the dmux_ops quiescence contract. QUIESCE disables the source
 * before PRE in this blanking plan, and POST runs before destination enable. Register only with evidence that this
 * order is supported. The caller keeps its private data alive through group
 * destroy and release of outstanding transaction references. The caller
 * serializes unregister against calls that enter through the provider
 * pointer. The two CRTC allocations and connector registrations must
 * remain valid through transaction completion or independent recovery.
 * Suspend, reset and unbind must call invalidate before tearing down
 * hardware. A held group or a group still owning Intel AUX cannot be
 * destroyed until the reset retirement path succeeds. The reset callback
 * may run only after the transaction enters HELD. Success proves both
 * endpoints stopped hardware activity, the integrated route restored, and
 * no prior firmware or link operation remains in flight. It runs without
 * modeset or authority locks and while the transaction pins remain held.
 * A failed reset must preserve all callback objects for a later retry.
 */
/* A PRESENT observer may return ENOMSG for rejected/missing visibility only
 * if it launches no hardware work. Fresh scanout/route checks then decide
 * whether guarded rollback can be attempted. All uncertain work stays held.
 */
struct dmux_phn16_hooks {
	struct module *owner;
	void (*get)(void *data);
	void (*put)(void *data);
	int (*reset)(void *data, struct dmux_drm_pins *pins,
		     const struct dmux_drm_panel_route *panel,
		     struct drm_crtc_commit *disabled, struct drm_crtc_commit *enabled);
	int (*validate)(void *data, enum dmux_route target);
	int (*stage)(void *data, enum dmux_stage stage, enum dmux_route target,
		     struct dmux_drm_pins *pins, const struct dmux_drm_panel_route *panel,
		     const struct dmux_phn16_scanout scanout[2],
		     struct drm_crtc_commit *disabled, struct drm_crtc_commit *enabled, const struct dmux_ticket *ticket);
};

struct dmux_phn16_provider *dmux_phn16_provider_create(
	struct dmux_drm_owner *owner, struct drm_connector *intel,
	struct drm_connector *nvidia, u32 display,
	const struct dmux_phn16_scanout initial[2], u64 generation,
	const struct dmux_phn16_hooks *hooks, void *data);
/* Native control serializes this against SUBMIT and verifies no transaction
 * or held pins remain. Fresh owner and route proof preserve AUX ownership.
 */
int dmux_phn16_provider_reauthorize(struct dmux_phn16_provider *,
	struct dmux_drm_owner *, const struct dmux_phn16_scanout [2], enum dmux_route);
int dmux_phn16_provider_destroy(struct dmux_phn16_provider *provider);
void dmux_phn16_provider_invalidate(struct dmux_phn16_provider *provider);
/* Retire a completed HELD transaction after the driver's reset proof.
 * Success leaves the group disabled. Destroy and create a fresh provider
 * before accepting a new authority generation.
 */
int dmux_phn16_release_after_reset(struct dmux_phn16_provider *provider);
int dmux_phn16_submit(struct dmux_phn16_provider *provider, u64 generation,
	enum dmux_route target, const struct dmux_phn16_scanout scanout[2],
	struct dmux_tx **out);

#endif
