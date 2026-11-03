# Experimental kernel handoff core

Current registry/driver publication continuation: [registry/README.md](registry/README.md).
There are now 67 component cases and real-source driver/kernel build checks.
No physical-panel hardware provider or actuator is registered. Older counts
below describe earlier checkpoints.

Latest Intel reservation continuation: [i915/README.md](i915/README.md).
The current suite has 59 cases; the 47-case paired-resource notes below remain
a historical checkpoint. No real paired hardware provider is registered.

Current continuation: paired endpoint acquisitions are implemented in
`dmux_drm.c`. See [paired-resource-pins.md](paired-resource-pins.md) for the
current 47-case KASAN result, driver boundary scope and remaining Intel work.

This implements transaction serialization, asynchronous completion tickets,
reference retention, bounded rollback and verified-reset release using actual
Linux workqueues, mutexes, completions and krefs. It has no UAPI or Intel/NVIDIA
hardware provider. Nothing in this directory has been loaded into the laptop's
running kernel. It cannot switch the panel yet.

## Concurrency contract

- All public operations require process context and a live owned reference.
  Acquire a group reference under the provider's lookup lock. Unpublish that
  lookup entry before destroying the registration reference.
- Callback code runs without the group mutex. A provider must not synchronously
  wait for its own transaction from a step or cleanup callback.
- One transaction occupies a group until successful cleanup, or until a verified
  reset releases a held transaction. Failed destroy returns EBUSY and preserves
  the registration reference.
- Async providers retain their own transaction reference until the final callback
  returns. Timeout of an observer does not cancel an operation or free its pins.
- Completion payload publication and signalling share the group mutex. Closing
  a synchronous operation and checking for a conflicting callback also share
  that mutex. A detected protocol conflict stops recovery and retains references.
- Commit versus topology invalidation has one mutex-protected linearization
  point. Invalidation before that point prevents commit; later invalidation
  disables future transactions without retroactively cancelling a completed one.
- Authority must also be checked and linearized by each real driver operation.
  The core's validation callback cannot manufacture DRM authority or hardware
  quiescence. A synchronous return promises quiescence even on failure.
- Held references are released only after reset_safe proves already completed
  reset/quiescence. It must not initiate an operation concurrent with firmware.

## Build and tests

Build the module without loading it:

```
make -C /lib/modules/7.3.4-arch1-2/build M=/mnt/files/optimus-research/kernel-handoff/core W=1 modules
```

Use a disposable matching Linux extraction and an isolated UML build directory:

```
python /mnt/files/optimus-research/kernel-handoff/run-kunit.py \
  --source /tmp/optimus-kernel-tests-p8dy5_yq/linux-7.3.4 \
  --build /tmp/optimus-kernel-tests-p8dy5_yq/build \
  --host-bin /tmp/optimus-kernel-tests-p8dy5_yq/host-tools/usr/bin
```

The runner adds only lib/dmux and its build entries to that disposable source.
It writes logs, source hashes and results under validation. The configuration
requests KASAN, lockdep, atomic-sleep and work-object debugging. Test results
must be read before claiming those checks pass. Hardware callbacks are fake;
these are kernel concurrency tests, not proof of physical handover safety.

The first expanded UML run passed 14 tests. See
`validation/dmux-kunit-final.log`, `validation/dmux-kunit-final-raw.log`,
`validation/dmux-kunit-final.config` and its source-hash manifest. KASAN and
lockdep were enabled; no sanitizer or locking report appears in that run.
UML testing does not establish multicore race-detector coverage. The separate
x86 QEMU configuration uses four vCPUs and strict KCSAN:

```
python /mnt/files/optimus-research/kernel-handoff/run-kunit.py \
  --source /tmp/optimus-kernel-tests-p8dy5_yq/linux-7.3.4 \
  --build /tmp/optimus-kernel-tests-p8dy5_yq/build-kcsan \
  --host-bin /tmp/optimus-kernel-tests-p8dy5_yq/host-tools/usr/bin \
  --arch x86_64 \
  --config /mnt/files/optimus-research/kernel-handoff/core/.kunitconfig-kcsan \
  --label dmux-kunit-kcsan
```

SMP/KCSAN results and allocation-failure testing must be assessed separately.

The four-vCPU strict KCSAN run also passed all 14 coordinator tests. Its raw
kernel log contains three baseline Linux reports: two in
ps2_do_sendbyte/ps2_interrupt and one in watchdog_check_skew. No report names
the dmux code. Therefore this is not a clean whole-kernel sanitizer run. Reports
are preserved in `validation/dmux-kunit-kcsan-raw.log`, and the manifest records
`kernel_diagnostics_clean: false`. Do not substitute the KUnit summary for raw
log review. The runner now copies raw output/config automatically and returns
status 3 for kernel diagnostics requiring review even if KUnit itself passes.

## Real DRM ownership component

`core/dmux_drm.c` and its header now retain both real primary files/devices and
master objects, reject leased or split authority, and provide guarded operation
admission against DRM master changes and unplug. Contention unwinds with EAGAIN;
no blocking cross-device master-lock acquisition is used. Revocation is
permanent, including after reacquisition of the same master object. Actual
i915/NVIDIA revoke hooks for suspend/reset/unbind and private-object reservations are still
missing. A local DRM-core patch now centrally tracks master generations. The
helper requires this patch and returns EOPNOTSUPP on stock kernels.
See `drm-integration.md` for the boundary and the real driver source trace.

The expanded UML suite passes 22 cases, including eight tests using real DRM
file/master/ioctl/lease/SRCU infrastructure on test devices. The runner now
includes both suites. These are kernel integration tests of ownership, not real
GPU handover tests. Expanded logs use the `dmux-drm-kunit-final` prefix.

## DRM-core authority-generation RFC

`patches/0001-drm-master-epoch.patch` adds a saturating master generation to
DRM devices and increments it centrally on master drop. Ownership admission
checks the captured generations under the real master locks. This closes
same-master reacquisition without relying solely on driver hooks. It provides
no switching ioctl and does not validate firmware order. The runner verifies
all three source preimages/results and applies the patch only to a matching
disposable tree. All preimages match the verified Linux 7.3.4 archive.

The latest UML run passes 24 tests with KASAN/lockdep and no diagnostic marker.
Two additional cases cover same-master reacquisition without driver-specific
revoke and epoch saturation. Exact current results use dmux-drm-epoch-kunit;
earlier 21/22-case results above remain historical evidence. SMP/KCSAN results
use dmux-drm-epoch-kcsan and must be reviewed for kernel diagnostics separately.

The final ownership suite adds a concurrent real DROP_MASTER thread held off by
an active admission guard. The final UML run passes 25 cases, with raw output,
source hashes and diagnostic results under dmux-drm-final-kasan. Final four-vCPU
results use dmux-drm-final-kcsan. The kernel patch's three files also round-trip
from verified upstream preimages to the exact current source using
verify-source.py. Historical smaller runs remain preserved.


## NVKMS private lifetime continuation

The experimental NVIDIA source now includes a borrowed-reference and retirement
API, with draining before DRM-private teardown. See nvkms-private-lifetime.md.
The runner copies those actual function bodies verbatim into six additional
kernel tests using real Linux semaphores/threads and a destruction double.
Final combined results are 31/31 in UML/KASAN/lockdep and 31/31 on four vCPUs with
strict KCSAN. The latter has a baseline clocksource-watchdog report and returns
an overall diagnostic-gate failure. This is not a real NVKMS removal or physical
handover test. Nothing was loaded or installed.

## Firmware return without a quiescence proof

`-ENOTRECOVERABLE` is reserved at the paired provider's step boundary for
an operation whose software call has returned without establishing
hardware quiescence. The transaction settles held, keeps both reservations
and never issues recovery or reverse actuation. The provider must prove
quiescence through the existing reset path before the coordinator can
release those references. `-EINPROGRESS` still means that a provider owns
a ticket and will report the operation's eventual disposition.

NVKMS patch 17 exposes the raw RM status and a submission disposition
inside modeset. A rejected request never enters RM. A failed submitted
switch is unresolved and skips AUX and link work. RM success is an
acceptance result and still requires a physical route observation and
first presentation. There is no paired provider to connect these
interfaces on hardware yet.

## Intel source shutdown boundary

In the matching Linux 7.3.4 source, `intel_ddi_disable_dp()` unprepares
the panel, disables PSR and ALPM, disables the backlight and performs
sink AUX operations. `intel_ddi_post_disable_dp()` subsequently requests
DP sink D3, disables the DDI buffer and turns off panel power. Source
handoff must keep AUX routed to Intel through these sink operations if
using this ordinary disable path. This path includes panel power-off and
therefore cannot implement a retained-frame handoff by itself.

`intel_atomic_commit_tail()` waits for flip work and signals hardware
completion but queues old-state cleanup separately.
`intel_atomic_cleanup_work()` releases the planes and signals
`cleanup_done`. A provider needs explicit evidence for display-engine
disable, AUX ownership and the old framebuffer lifetime. Treat queueing
an atomic disable as insufficient. Any blanking plan using this path
still requires physical link-training and panel-power validation in both
directions.

## Route observation before destination enable

The core's nine-stage plan requires a successful destination route
observation between SWITCH and both ENABLE and POST. A second route
observation still precedes PRESENT. NVKMS patch 18 separates submission
and AUX settling from destination link work for the paired entry point.
Its destination helper rechecks NVIDIA's reported discrete route before
triggering the link. The existing NVKMS ioctl retains its legacy ordering.

A route read can confirm the reported route. It cannot prove firmware
quiescence or first presentation. Both still require evidence from the
paired provider. An asynchronous completion cannot return EINPROGRESS as
a final disposition. The ticket remains pending for a real completion.

The source drain helper waits for the exact CRTC commit under an existing
paired reservation. A provider must retain that commit when submitting
the source disable. The atomic helper keeps the per-CRTC commit reference
in `state->crtcs[index].commit` for the active-to-disabled transition.
Capture that reference from the submitted atomic state, rather than
sampling an unrelated current commit after publication. Reject missing
commit evidence. The helper requires hardware and cleanup completions
and rejects superseded, active or attached CRTC state. Its snapshot must
be coupled with modeset exclusion and a fresh paired authority check.

The source disable builder and commit accessor are in dmux_drm.c.
The provider owns the modeset acquire context and handles EDEADLK with
DRM backoff. Preparation changes only the staged eDP CRTC, planes and
connector. Revalidate source ownership and serialize competing commits
before submission. When the driver accepts the commit, retain the
per-CRTC reference from the still-referenced atomic state. If the
reference is missing after accepted submission, the event outcome is
unresolved and must preserve both pins.

The builder can also be used on its own. Its test calls DRM's commit setup
on a fixture and proves the reference survives dropping the atomic state.

## i915 guarded publication

Linux patch 5 keeps driver atomic checking and predecessor readiness
outside paired authority locks. The caller retains modeset locks and
paired endpoint pins. Its enter callback uses nonblocking authority
admission around the state swap.

Linux patch 6 lets i915 publish its guarded commit callback through the DRM
endpoint registry. `dmux_drm_submit_source_disable()` stages the disable,
rechecks both DRM owners and endpoint registrations at the swap, and returns
the exact CRTC commit. i915 checks the gate and pinned generation within the
same admission window. The caller releases modeset locks before waiting for
the exact commit to drain. The separate commit registration entry point
preserves the existing pin-only callback layout.

The final KASAN/lockdep run passed 77 cases and the three affected Linux
objects compiled under `W=1` and `KCFLAGS=-Werror`. The commit submission
fixture uses a driver boundary double. Physical provider integration and
runtime lock ordering remain unvalidated.

## NVIDIA guarded source disable

NVIDIA patch 19 registers its source-disable callback with the same DRM
registry. It checks the disable scope and prepares the commit first, then
holds the paired authority and NVIDIA reservation guards only during the
state swap. The guarded path reports `-ENOTRECOVERABLE` if NVKMS apply or
the exact flip completion fails after publication. The coordinator keeps
the entire atomic state on the pair until independent recovery can release
it, and bars another disable submission while that result is unresolved.
Both driver objects compile with the registry enabled. The KUnit fixture
injects the failure at the driver commit boundary after a real DRM swap.

After waiting outside DRM locks, a provider can use
`dmux_drm_source_begin()` to revalidate the exact disabled source while
holding both DRM master mutexes and the source CRTC lock. Contention
returns immediately. Unresolved submission, stale commits and withdrawn
endpoints bar admission. A successful guard must be ended by the same task
with `dmux_drm_source_end()`. The guard covers the DRM state and authority
checks. The provider still supplies the firmware and AUX sequencing and
its runtime lock order.
