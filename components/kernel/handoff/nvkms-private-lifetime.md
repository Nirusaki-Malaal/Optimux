# NVKMS private-device reservations

The experimental driver now has an allocation-owner reference and borrowed
private-device reservations. This is local RFC code and is not upstream PR 1557.
No new code has been loaded into the laptop kernel.

## Why draining is required

FreeDevice previously freed the RM/KMS handles, closed the GPU and released the
private semaphore/device immediately. A DRM device reference does not keep this
NvKmsKapiDevice alive. Merely delaying that destructor is insufficient: closing
the NVKMS client also stops and flushes an event worker whose callbacks reference
DRM's private nv_drm_device. Keeping the KAPI object after DRM private teardown
would leave those callbacks pointing at freed state.

The implementation therefore drains reservations BEFORE nv_drm_dev_unload
starts fbdev/modeset/private-state cleanup. Existing teardown then closes the
NVKMS client and flushes callbacks while their DRM owner is still alive.

## Implemented API and ordering

- AllocateDevice publishes referenceCount=1 only after successful allocation.
  A second semaphore is allocated before GPU open and initialized empty.
- retainDevice increments under pSema only while live, non-retiring and below
  U32_MAX. Caller already owns a live publication/borrowed reference and pins
  the supplying module. It must not obtain a reference through a stale pointer.
- releaseDevice cannot consume the allocation owner's last reference. The last
  borrowed release wakes the destruction owner AFTER its final device access.
- deviceIsRetiring reads retirement under pSema. This is a lifetime observation,
  not authorization to mutate hardware or cancellation of a started operation.
- retireAndDrainDevice marks retirement under pSema, rejects new reservations,
  then waits outside that semaphore until all borrowed references are returned.
  The allocation owner serializes terminal calls and retains its own reference.
- FreeDevice drains, then invokes the original synchronous resource destruction.
  Allocation-failure paths destroy unpublished objects directly; early paths
  free only allocations acquired before GPU open.
- nv_drm_dev_unload drains before fbdev shutdown, nv_dev->lock and modeset
  cleanup. Normal clients have no borrowed reservations and do not wait.

Do not call terminal drain from a borrower or NVKMS event worker, or hold a lock
needed by a completion while draining. Source tracing shows PCI removal calls
nvidia_modeset_remove before taking NV Linux device-list/ldata locks. The PCI
core's surrounding remove context and future provider lock/PM ordering still
need integrated validation. Reservations must cover every asynchronous use and
remain held after observer timeout. No timeout is allowed to authorize freeing
objects still referenced by unresolved firmware. Without a quiescence/reset
proof, drain can remain blocked; reset/recovery integration is not implemented.

NVKMS callbacks close/flush before their DRM owner is freed. No event callback
pointer is cleared unsafely while a worker may be using it. The new API does not
close NVKMS early, release scanout buffers or switch any display.

## ABI and packaging

Both KAPI headers use 620.70.06-display-mux-rfc2. The existing first-field version
guard rejects stock and rfc1 tables before writing new entries. Mixed old/new
modules must not be used. The built modules contain the rfc2 tag. Patch 7 carries
the standalone allocation fix from PR 1557; patch 8 adds reservations and the
DRM teardown drain. Eight patches reproduce all 41 tracked changed files. The
earlier boot-tested v3 image remains unchanged and does not contain patches 6-8.

## Executed tests and limits

The actual reservation function bodies are copied verbatim by run-kunit.py into
an isolated KUnit build. Function and full-source hashes are recorded. The test
uses real Linux semaphores and kernel threads, with a minimal device shape and
a destruction boundary double. This tests the actual synchronization algorithm,
not the complete NVKMS layout, real RM/KMS destruction, event flushing or hardware
unbind behavior.

Six cases cover NULL inputs, owner-reference protection/overflow, permanent idle
retirement, delayed FreeDevice, two-holder release ordering, and drain before
caller-private cleanup. Combined with the existing coordinator/DRM cases:

- UML KASAN/lockdep: 31/31 PASS, no kernel diagnostic marker.
- Four-vCPU strict KCSAN: 31/31 PASS; one baseline clocksource-watchdog report.
  Overall diagnostic gate returns 3, not a clean whole-kernel result. No report
  names the handoff/lifetime code.
- Actual allocation/lifetime bodies under host ASan/UBSan: eight cases PASS,
  including failure of the new drain-semaphore allocation.
- Actual query/ABI tests and all five negative controls: PASS, including rfc1
  mismatch rejection.
- Full experimental NVIDIA module build: PASS. Nothing installed or loaded.

Logs use dmux-nvkms-lifetime-final-kasan/-kcsan and nvidia-kapi-reservation
prefixes under validation. Reconstructing and building sources does not prove a
safe physical panel handover.

## Still required for a hardware provider

Add a provider-side lookup under real DRM authority/unplug protection that
obtains this reservation before using nv_drm_device/pDevice; retain DRM
file/module, device/PM and framebuffer resources as well. Add session/reset/
suspend invalidation, prove every completion path releases exactly once, and
validate real removal/PM/event-worker lock interactions. Settle the Intel
PSR/AUX/panel-power sequence and firmware-derived peer grouping before exposing
actuation. No capable paired provider or shared switching UAPI exists yet.
