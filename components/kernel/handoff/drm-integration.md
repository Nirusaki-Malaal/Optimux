# Paired DRM ownership and driver integration

The local `core/dmux_drm.c` now implements real DRM file/device ownership and
operation admission. It is compiled into the experimental module alongside the
transaction core. No ioctl, platform registration or actuator is exposed.

## Implemented boundary

`dmux_drm_owner_create` accepts kernel-held files associated with two distinct
registered DRM devices. It requires the experimental DRM-core authority-generation
patch; on a stock kernel it returns EOPNOTSUPP. It validates the driver's actual fops before reading
private_data, then checks the file backpointer, device and primary minor. Render
files, wrong-device files, split ownership and lessees are rejected. Both real
files, devices and master objects are retained. Device order is independent of
the requested switching direction.

A zero-initialized `dmux_drm_guard` admits one operation while holding both DRM
master mutexes and both unplug SRCU scopes. Master locks use trylock: contention
returns EAGAIN and unwinds completely, rather than waiting across drivers.
Active guards cannot be overwritten. A successful guard owns an owner reference
until end; a caller dropping its reference cannot free locked state. Final fput
and device/master release happen after all guard locks/SRCU scopes are released.

The local DRM-core patch increments a saturating master_epoch under master_mutex
before every master drop, including when no driver callback exists. An owner
captures both epochs and verifies them during each guarded admission. Comparing
master pointers alone is insufficient because DROP_MASTER/SET_MASTER can reuse
the same object. U64_MAX refuses new owners and further increments saturate.
Tests exercise the real DRM ioctls with and without the test driver's explicit
revoke hook. All three patch preimages match the verified kernel.org archive.
The patch is a local RFC, not an accepted upstream interface.

An owner can additionally be permanently revoked with dmux_drm_owner_revoke.
The provider must still wire suspend/reset and unbind paths and invalidate the
transaction group on authority/topology changes. Those actual i915/NVIDIA hooks
and the paired hardware provider remain unimplemented. Epoch validation is not
hardware cancellation, private-object lifetime protection or a firmware proof.

The guard is an authority admission scope, not a token authorizing future work.
Submit the specific operation at an established driver boundary and end the
guard before waiting for asynchronous completion. Driver locking with modeset,
PM and NVKMS locks must be established before those calls are made under a
guard. Unresolved operations still require independent transaction pins and
private-object lifetimes after the guard ends. Do not synchronously unplug a
device or wait for the same transaction from inside its guard.

## Real driver trace and remaining edits

Matching Linux 7.3.4 source is recorded in source-verification.json.

- `drivers/gpu/drm/i915/i915_switcheroo.c`: existing switching requires open_count
  zero and invokes device suspend/resume. It is unsuitable for a running niri
  session and is not reused by this implementation.
- `drivers/gpu/drm/i915/display/intel_ddi.c`, intel_ddi_disable_dp: normal eDP
  disable marks link inactive, unprepares the panel, disables PSR/ALPM and turns
  the backlight off. Calling that normal path after NVIDIA PRE has entered
  retained-frame mode could violate the retention sequence. A dedicated paired
  handoff path must settle PSR, AUX ownership, panel power and backlight behavior.
- `drivers/gpu/drm/i915/display/intel_display.c`, intel_atomic_commit_tail: waits
  dependencies and flips and later marks hw_done. Its ordinary commit flow does
  not itself certify a special retained-frame handoff. A timeout-returning
  helper or a logged hardware warning is not a successful quiescence proof.
- NVIDIA `src/nvidia-modeset/kapi/src/nvkms-kapi.c`, FreeDevice: frees KMS/RM
  objects, closes the GPU and frees its semaphore/device. A drm_device reference
  alone does not retain that private NvKmsKapiDevice across removal. The provider
  needs a private-object lifetime reservation integrated with unbind and reset.
- NVIDIA `src/nvidia-modeset/src/nvkms-rm.c`, nvRmMuxPre/Switch/Post: private
  firmware entry points exist, but Boolean results do not establish peer DMA
  quiescence, physical-operation cancellation or first-frame presentation.

Next integration work must add private lifetime reservations and real revoke
hooks to both drivers, firmware-derived panel pairing, and a jointly validated
retained-frame sequence before registering a capable paired provider. No
sequence is advertised as validated from these source traces alone.

## Validation scope

The expanded UML run passes 25 cases with KASAN/lockdep and no diagnostic marker:
14 coordinator cases plus eleven ownership cases. DRM tests use real DRM files,
masters, get/put, master-drop/set ioctls, lease objects and unplug SRCU behavior;
only the DRM devices/driver hardware are test fixtures. A competing kernel
thread runs DROP_MASTER while a guard is active, confirming serialization at
the real DRM master lock and rejection of the owner afterward. They do not use the
physical GPUs or exercise real i915/NVIDIA removal. Source hashes, raw output
and configuration are in validation/dmux-drm-final-kasan-*.

The expanded SMP/KCSAN result must be read separately; its current prefix is
validation/dmux-drm-final-kcsan. Earlier whole-kernel
KCSAN reports in PS/2 and clocksource code remain preserved and are not a clean
sanitizer result. Allocation-failure injection and long-running stress remain
unexecuted. No module was loaded or installed and no panel switch occurred.
