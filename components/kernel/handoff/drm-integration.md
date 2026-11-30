# DRM ownership

A handoff owner retains both primary DRM files, their master identities and
captured authority epochs. Full current masters qualify; lessees do not.

`dmux_drm_begin` enters unplug protection and tries both master mutexes in a
stable order. Contention returns `EAGAIN`; callers release all guards before
retrying. Success holds the paired authority boundary only for submission.
Sleeping completion waits occur outside that boundary.

A master drop/reacquisition invalidates the captured epoch even when the same
master object is reused. The stock SDK obtains epochs from driver callbacks
rather than a field added to `drm_device`.

Endpoint lookups retain publication identity and provider code. Pin acquisition
may sleep, so authority is checked before and after it. Module, framebuffer,
file, PM and private references survive asynchronous operations and uncertain
outcomes.

The manual UAPI authenticates supplied files against published driver fops
before reading DRM-private data. It validates the panel pair and modes before
creating a platform transaction. Headers define the ownership and locking rules
for each operation.
