# Endpoint registry

A driver publishes callbacks after its private resources are initialized and
withdraws discovery before teardown. Lookups retain the DRM allocation and
provider module. Withdrawal does not turn an old endpoint into a new publication.

The baseline uses `drm_handoff_*`; the stock SDK exports `optimus_handoff_*`.
The stock compatibility header maps coordinator calls to that separate namespace.

## Callback contract

- `pin` validates authority and lifecycle across sleeping PM work.
- A successful pin retains framebuffer, file, device and private/PM resources.
- `unpin` unwinds those resources before the final module reference is dropped.
- Commit submission revalidates admission at state publication.
- Route, identity, phase and MUX callbacks describe one live panel observation.

The registry lock protects publication and reference admission. It is released
before callbacks, PM operations and destructors. Drivers must drain outstanding
private borrowers during teardown.

The stock ABI also supplies authority, PSR and AUX callbacks. Epochs live in
driver state; PSR evidence belongs to an exact CRTC commit; AUX reservations are
owned by a live transaction. These interfaces are version-matched integration
contracts, not a stable cross-kernel binary ABI.
