/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef DMUX_DRM_H
#define DMUX_DRM_H
#include <linux/types.h>
struct drm_device;
struct drm_display_mode;
struct drm_atomic_commit;
struct drm_connector;
struct drm_crtc;
struct drm_modeset_acquire_ctx;
struct drm_crtc_commit;
struct file;
struct module;
struct drm_framebuffer;
struct dmux_drm_owner;
struct dmux_drm_pins;
struct dmux_ticket;
/* Zero-initialized process-context scope. Do not copy or pass between tasks. */
struct dmux_drm_guard {
	struct dmux_drm_owner *owner;
	int srcu[2];
};
/* Caller owns incoming file/device references. No userspace fd parsing here.
 * Only driver-owned primary fops and full (non-lessee) current masters qualify.
 * Requires the DRM core authority-epoch patch; stock kernels return EOPNOTSUPP.
 * Master drops are tracked centrally, including same-object reacquisition.
 * The paired provider still needs suspend/reset and unbind revoke hooks, and
 * must invalidate the transaction group on all authority/topology changes.
 */
struct dmux_drm_owner *dmux_drm_owner_create(struct drm_device *a,
	struct file *fa, struct drm_device *b, struct file *fb);
bool dmux_drm_owner_same_devices(struct dmux_drm_owner *, struct dmux_drm_owner *);
void dmux_drm_owner_get(struct dmux_drm_owner *);
void dmux_drm_owner_put(struct dmux_drm_owner *);
void dmux_drm_owner_revoke(struct dmux_drm_owner *);
/* Fail with EAGAIN on master-lock contention; never block behind another
 * device's driver callback. The guard holds both master mutexes and unplug
 * SRCU sections. It establishes a real authority admission boundary, not a
 * persistent permission token. Launch an operation under this scope, then end
 * before waiting for async completion. Never acquire modeset/PM/NVKMS locks
 * here unless the paired provider has established the complete lock order.
 * An unresolved operation continues to own independent transaction pins.
 * The caller holds a live owner ref at begin. A successful guard owns its own
 * reference until end. Reusing an active guard returns EBUSY without clearing
 * it; all other failures clear the guard.
 */
int dmux_drm_begin(struct dmux_drm_owner *, struct dmux_drm_guard *);
void dmux_drm_end(struct dmux_drm_guard *);
/* Capture the validated endpoint generation while its guard is held. This
 * value is checked again by the endpoint reservation after sleeping PM work.
 * It is not authority to switch or a userspace-supplied permission bit.
 */
int dmux_drm_guard_epoch(struct dmux_drm_guard *, struct drm_device *, u64 *);
/* Trusted driver callbacks, no hardware mutation. Caller owns live incoming
 * endpoint, framebuffer and callback-data references for the entire pins
 * lifetime. get must recheck the supplied file/epoch across sleeping work,
 * retain private/FB/PM resources, and unwind completely on failure. put must
 * finish synchronously. Callback code is module-pinned before first use.
 */
struct dmux_drm_pin_ops {
	struct module *owner;
	int (*get)(void *, struct drm_device *, struct file *, u64,
		   struct drm_framebuffer *, void **);
	void (*put)(void *, void *);
};
struct dmux_drm_endpoint {
	struct drm_device *dev;
	struct drm_framebuffer *fb;
	struct dmux_drm_pin_ops ops;
	void *data;
};
/* No locks held by caller. Acquire outside the paired guard, then revalidate
 * both authorities before publishing. Pins preserve lifetime, not permission:
 * every subsequent hardware operation still needs its own admission check.
 * This does not validate peer identity, modes or a physical switching plan.
 */
int dmux_drm_pins_get(struct dmux_drm_owner *,
	const struct dmux_drm_endpoint endpoints[2], struct dmux_drm_pins **);
void dmux_drm_pins_put(struct dmux_drm_pins *);
/* Resolve actual published driver callbacks, retain their module references
 * through cleanup, and acquire the pair through the same authority boundary.
 * Publication is not evidence that the devices share a physical panel.
 */
int dmux_drm_registered_pins_get(struct dmux_drm_owner *owner,
	struct drm_device *a, struct drm_framebuffer *fa,
	struct drm_device *b, struct drm_framebuffer *fb, struct dmux_drm_pins **out);
/* Prepare one active, un-cloned eDP CRTC for a blanking handoff. The
 * current primary framebuffer must match the pair's source reservation.
 * No hardware is touched. Caller holds endpoint pins and unplug protection,
 * owns an acquire context, and handles deadlock backoff and lock release.
 * Before submit the provider must revalidate authority and exclude competing
 * commits. Driver atomic check may impose additional constraints.
 */
int dmux_drm_prepare_source_disable(struct dmux_drm_pins *, struct drm_connector *,
	struct drm_crtc *, struct drm_modeset_acquire_ctx *,
	struct drm_atomic_commit **out);
/* Build destination state without publishing it. Caller holds endpoint pins
 * and unplug protection, supplies the validated panel/mode and handles lock
 * backoff. Driver atomic check, route/AUX admission and commit remain required.
 */
int dmux_drm_prepare_destination(struct dmux_drm_pins *, struct drm_connector *,
	struct drm_crtc *, const struct drm_display_mode *, struct drm_modeset_acquire_ctx *,
	struct drm_atomic_commit **out);
/* Retain the exact commit from a successful submission, while the submitted
 * atomic state is still referenced. Never substitute the live CRTC's commit.
 */
struct drm_crtc_commit *dmux_drm_source_commit_get(struct drm_atomic_commit *,
	struct drm_crtc *);

/* Prepare and submit through the reserved driver's optional commit hook.
 * Caller owns the modeset acquire context, keeps pins through drain, and
 * serializes submissions on the pair, and handles backoff and lock release.
 * Success returns one commit reference. If publication cannot be confirmed
 * safe to drain, -ENOTRECOVERABLE retains the atomic state on the pins and
 * bars further submissions. The caller must keep the pins until independent
 * recovery establishes hardware quiescence.
 */
int dmux_drm_submit_source_disable(struct dmux_drm_pins *, struct drm_connector *,
	struct drm_crtc *, struct drm_modeset_acquire_ctx *, struct drm_crtc_commit **out);
/* Drain active planes with a real flip completion before disabling a head
 * whose shutdown removes its completion-event callback.
 */
int dmux_drm_submit_source_drain_disable(struct dmux_drm_pins *, struct drm_connector *,
	struct drm_crtc *, struct drm_modeset_acquire_ctx *, struct drm_crtc_commit **out);
/* Wait for the exact submitted source disable while the pair remains pinned.
 * Caller owns a live commit reference and serializes conflicting modesets.
 * After cleanup, reject an unplugged endpoint, a superseding commit or any
 * still-attached plane/connector. CRTC lock contention returns EAGAIN.
 * Timeout is only an observation. This does
 * not itself establish exclusive AUX ownership or authorize a MUX operation.
 */
int dmux_drm_wait_crtc_disabled(struct dmux_drm_pins *, struct drm_crtc *,
	struct drm_crtc_commit *, unsigned long timeout_jiffies);

/* Revalidate the exact drained commit at actuation. The provider holds both
 * pins and the commit ref throughout. Admission never waits and leaves both
 * master mutexes, unplug protection and the source CRTC lock held on success.
 * The provider must independently establish AUX ownership and lock order.
 */
struct dmux_drm_source_guard {
	struct dmux_drm_guard pair;
	struct drm_crtc *source;
};
int dmux_drm_source_begin(struct dmux_drm_pins *, struct drm_crtc *,
	struct drm_crtc_commit *, struct dmux_drm_source_guard *);
void dmux_drm_source_end(struct dmux_drm_source_guard *);

/* One instance per verified physical panel, across transaction lifetimes.
 * Provider keeps both connectors registered, pins their drivers and serializes
 * all route operations, resets and removal. Initialize the identity once.
 * Do not copy this object or drop it while intel_aux_held is set. After an
 * uncertain submission only independent hardware recovery may retire it.
 */
struct dmux_drm_panel_route {
	struct drm_connector *intel_panel;
	struct drm_connector *nv_panel;
	u32 display;
	u32 acpi_id; /* Expected by the verified platform pairing. */
	bool intel_aux_held;
	bool uncertain;
};
/* Bind the captured V1.20 platform from the integrated route. Caller
 * keeps both registered connectors alive and provider operations serialized.
 * Pass a zero-initialized persistent route. On error it remains untouched.
 */
/* Passive board GPIO observation only; never authorizes recovery or release. */
int dmux_phn16_read_mux_gpio(const struct dmux_drm_panel_route *, u64 *raw);
int dmux_drm_bind_platform_panel(struct dmux_drm_pins *pins,
	struct drm_connector *intel, struct drm_connector *nvidia, u32 display,
	struct dmux_drm_panel_route *out);
int dmux_platform_read_mux_state(const struct dmux_drm_panel_route *route, u64 *raw);

int dmux_drm_bind_phn16_panel(struct dmux_drm_pins *, struct drm_connector *intel,
	struct drm_connector *nvidia, u32 display, struct dmux_drm_panel_route *out);
int dmux_drm_validate_panel_route(struct dmux_drm_pins *, struct dmux_drm_panel_route *,
	bool *discrete);
/* Retry only read-only EAGAIN observations, dropping every lock before sleeping. */
int dmux_drm_wait_panel_route(struct dmux_drm_pins *, struct dmux_drm_panel_route *,
	bool *discrete, unsigned int timeout_ms);
/* Retry only PRE/POST refusals proven not submitted, without holding locks. */
int dmux_drm_wait_mux_phase_admission(struct dmux_drm_pins *, struct drm_crtc *,
	struct drm_crtc_commit *, struct dmux_drm_panel_route *, struct drm_crtc *,
	bool post, u32 *rm_status, unsigned int timeout_ms);
int dmux_drm_reopen_intel_aux(struct dmux_drm_pins *, struct dmux_drm_panel_route *);

/* Submit through the reserved NVIDIA panel while the exact source stays
 * disabled. The paired provider must already own the physical panel mapping
 * and have completed its source AUX sequence. Serialize operations on the
 * pair. A successful submission requires independent route verification.
 * Treat -ENOTRECOVERABLE as held and retain the pair until recovery.
 */
int dmux_drm_submit_mux_switch(struct dmux_drm_pins *, struct drm_crtc *,
	struct drm_crtc_commit *, struct dmux_drm_panel_route *, u32 *rm_status);

int dmux_drm_wait_mux_switch_admission(struct dmux_drm_pins *, struct drm_crtc *,
    struct drm_crtc_commit *, struct dmux_drm_panel_route *, u32 *rm_status,
    unsigned int timeout_ms);

/* Blanking PRE and POST while the exact source stays disabled. The caller
 * owns the firmware sequence. The destination CRTC must be idle. POST requires
 * a prior Intel AUX reservation and a verified target route.
 */
int dmux_drm_run_mux_phase(struct dmux_drm_pins *, struct drm_crtc *,
	struct drm_crtc_commit *, struct dmux_drm_panel_route *, struct drm_crtc *destination,
	bool post, u32 *rm_status);

/* Read a known physical route from the reserved NVIDIA panel. The output
 * is valid only on success. Readback alone does not prove AUX ownership.
 */
int dmux_drm_read_mux_route(struct dmux_drm_pins *, struct drm_connector *,
	u32 display, bool *discrete);

/* The paired provider holds the endpoint pins, exact source commit and
 * connector/CRTC references, verifies the physical pair, and excludes other
 * firmware/AUX users through completion. The caller serializes operations,
 * backs off on -EDEADLK and drops ctx locks on every return.
 */
/* NVIDIA can issue link work before the atomic check. -EINPROGRESS with
 * no output commit means the link request was admitted and DRM detection
 * is pending. Drop modeset locks, retain the transaction and its pins,
 * and retry on connector reprobe. A provider using dmux_ops must arrange
 * its own retry/completion ticket. No DRM flip was published on this path.
 * Subsequent failures require link quiescence before rollback or unpin.
 */
struct dmux_drm_destination {
	struct drm_crtc *source;
	struct drm_crtc_commit *disabled;
	struct dmux_drm_panel_route *route;
	struct drm_connector *panel;
	struct drm_crtc *crtc;
	const struct drm_display_mode *mode;
};
int dmux_drm_submit_destination(struct dmux_drm_pins *,
	const struct dmux_drm_destination *, struct drm_modeset_acquire_ctx *,
	struct drm_crtc_commit **out);

/* Run from the DMUX_ENABLE step with the current ticket. The transaction
 * retains its pins across retries. Return any commit reference to the
 * provider even if observing cleanup timed out, so reset can retire it.
 * The timeout bounds retries and cleanup observation. Driver calls can
 * take longer. Successful cleanup still requires a presentation check.
 */
int dmux_drm_enable_destination(struct dmux_drm_pins *,
	const struct dmux_drm_destination *, const struct dmux_ticket *,
	unsigned int timeout_ms, struct drm_crtc_commit **out);

/* Wait for vblank sequence progress on the exact destination commit and
 * reserved primary framebuffer. Caller holds pins and object references.
 * This is a scanout prerequisite for PRESENT. Panel output confirmation
 * still requires the platform presentation callback.
 */
int dmux_drm_wait_scanout(struct dmux_drm_pins *, struct drm_connector *,
	struct drm_crtc *, struct drm_crtc_commit *, unsigned long timeout_jiffies);

/* Restore an exact disabled source after a local pre-firmware failure.
 * Provider must prove PRE was never accepted. Set source and crtc to the
 * same CRTC, with its disabled commit. Caller handles lock backoff and
 * verifies completion and presentation before reporting a recovered source.
 */
int dmux_drm_restore_source(struct dmux_drm_pins *,
	const struct dmux_drm_destination *, struct drm_modeset_acquire_ctx *,
	struct drm_crtc_commit **out);

#endif
