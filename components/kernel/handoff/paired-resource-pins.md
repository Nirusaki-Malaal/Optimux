# Paired resource pins

The coordinator acquires both endpoint reservations before publishing a handoff.
Each reservation owns the resources needed by its callbacks: DRM allocation,
file, framebuffer, private lifetime and runtime PM.

Acquisition runs outside the paired master guard. Once both pins exist, the
coordinator rechecks authority and endpoint generations before submission.
Partial acquisition failures unwind synchronously.

Unpin order matters: release framebuffer/private work before the final device,
file and provider-module references. Final `fput` and destructors run outside
coordinator and authority locks.

Pins preserve lifetime, not permission. Hardware operations still require fresh
admission. An unresolved operation retains its resources. A held transaction
can be released only after the provider verifies completed reset/quiescence and
a safe route.

`dmux_drm.h` and the driver endpoint headers define the exact call contracts.
