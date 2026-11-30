# Published driver resource endpoints

The local DRM registry connects the real Intel/NVIDIA reservation callbacks
to the coordinator's paired resource acquisition. It has no switching UAPI,
no physical panel pairing and no actuator.

## Implementation

`drm_display_handoff.c/.h` is packaged as Linux RFC patch 3. It compiles into
DRM when the existing experimental DRM_DMUX_AUTH_EPOCH option is enabled.
The original master-epoch patch is unchanged. No new config option or ioctl
number is introduced at this stage.

The registry accepts one endpoint per DRM device, requires its callback module
to match the driver's primary file-operations module, and retains the DRM
allocation. Registration does not pin the driver's module against its own
module_exit. Each successful lookup instead retains both the endpoint and
the callback module. Unregister removes discovery and permanently marks the
old object offline. Re-registering the same DRM device creates a new object;
an old lookup reference never becomes live again.

No registry lock is held across callbacks, PM or reference destruction. In
particular, unregister does not wait for an acquisition sleeping in PM resume:
removal may already hold a device lock that resume requires. A callback
admitted before withdrawal may start or finish afterward. Its lookup reference
keeps callback code and the DRM allocation alive, but its driver helper must
independently acquire private lifetime through the driver's gate. No raw
private callback-data pointer is stored in the registry. A callback finishing
after withdrawal has its acquired reservation released and returns ENODEV.

Unpin remains callable after withdrawal while the lookup reference is held.
The driver retains responsibility for draining private reservations before
teardown. A caller must keep its lookup reference until unpin has returned.
Publication and the available flag do not grant authority to mutate hardware.

Linux patch 6 adds opt-in guarded commit registration with
`drm_handoff_endpoint_register_commit()`. The existing pin-only registration
and callback layout remain compatible with the current NVIDIA source. The
registry checks the registered device and endpoint availability before
dispatching, with the lookup reference and reservation held by the caller.
i915 checks its private lifetime and calls the paired authority guard at the
state swap. A later withdrawal cannot retroactively change an accepted
submission into a rejection. See `validation/dmux-endpoint-submit-results.json`.

`dmux_drm_registered_pins_get` resolves both published endpoints, takes the
paired owner's actual DRM files/epochs, and acquires them through the existing
lock-free-over-PM pairing code. After both acquisitions it rechecks both
publication states. It retains lookup/module references through reverse-order
cleanup. It still does not establish a shared physical panel or a validated
switching sequence.

## Real driver hooks

Linux patch 4 adds i915 publication after runtime PM/display setup. Retirement
closes the gate, withdraws publication and drains borrowed resources before
unregister can disable PM/display state. A publication racing retirement or
a lifecycle-generation change is withdrawn again before returning an error.
Patch 2 remains frozen. Verify both with `i915/verify.py`.

NVIDIA patch 10 publishes after DRM/fbdev initialization and withdraws before
private teardown. The all-device removal path now uses DRM unplug before
teardown, matching the single-device removal path and the new callbacks'
unplug contract. All ten patches reproduce 43 changed files. The newly tracked
private-header preimage was compared byte-for-byte with the official pinned
620.70.06 tag before packaging.

These hooks publish resource reservation callbacks only. They do not announce
dynamic-switch support. Suspend/reset/session integration, actual provider
operations and firmware-derived peer grouping remain outstanding.

## Tests

The kernel suite includes eight registry cases in addition to the previous
59 cases. They exercise the actual registry built into DRM and the actual
Intel/NVIDIA publication/reservation function bodies on test DRM devices:

- Successful paired lookup and balanced resource cleanup.
- Missing peer rejection before PM work.
- Permanent invalidation of an old handle after re-publication.
- Withdrawal during the endpoint's own PM acquisition, without waiting for
  that callback and deadlocking it.
- Withdrawal of the first endpoint during acquisition of its peer.
- Intel retirement withdrawing its endpoint and preventing re-publication.
- Duplicate publication and mismatched callback-module rejection.
- A kernel thread holding a successful lookup across withdrawal, then refusing
  a new pin and releasing its reference safely.

Private driver shapes, NVKMS and tracked Intel wakeref operations remain
boundary doubles in KUnit. This is not a real device-unbind/module-unload test
or an upstream-bug reproduction. Source, full driver compilation and hardware
validation are separate evidence scopes. No code has been installed or loaded.

## Current executed results and build scope

- Final UML/KASAN/lockdep: 67/67 PASS, no diagnostic markers.
- Final four-vCPU strict KCSAN/lockdep: 67/67 PASS; one clocksource watchdog
  report leaves the diagnostic gate failed with exit 3.
- Actual custom vmlinux with the registry built into DRM: PASS, artifact and
  config/export hashes preserved under kernel-handoff/artifacts and validation.
- Actual i915 linked object: PASS with W=1 and KCFLAGS=-Werror, with registry
  registration/unregistration imports inspected.
- Actual NVIDIA enabled publication object: PASS with W=1 and registry imports
  inspected. Its successful conftest uses the genuine vmlinux export table,
  without bypassing a missing symbol table. This is not a complete custom
  NVIDIA module link or hardware runtime validation.
- Stock-header NVIDIA modules and coordinator module: PASS, but their registry
  branch is disabled. Do not substitute those builds for the enabled checks.
- Custom coordinator module: PASS after modules_prepare; expected 7.3.4
  vermagic and all five registry imports inspected in the fresh .ko.
- Patch round-trips and current-source equivalence: PASS.
- Registry checkpatch: no errors, one MAINTAINERS warning and four alignment
  checks. This is not a clean style check.

A vmlinux-only export table was copied to Module.symvers for the same build's
NVIDIA conftest and coordinator link. It is an actual generated table, not a
complete all-modules export table. Do not claim that missing modular helper
exports or full NVIDIA module link behavior have been validated from it.

The initial custom external-module build lacked scripts/module.lds because
modules_prepare had not been run. Make compiled objects/modpost but left an
old .ko in place. Inspecting vermagic/imports caught that stale artifact. The
final prepared build generated the linker script and relinked a new .ko;
only that result is recorded as the custom module pass.

Exact sources, diagnostic gates, binary hashes, failed attempts and remaining
work are in validation/endpoint-registry-results.json. These are new feature
checks, not a real upstream-bug reproduction. No new issue or PR was created.

## NVIDIA system suspend admission

The current local driver adds a status-returning preflight before NVRM invokes
NVKMS suspend. It refuses live handoff borrowers or private-lock contention,
validates all devices before mutation, closes gates and increments lifecycle
generations, then withdraws endpoint discovery. Final resume republishes fresh
endpoint identities. A suspend/resume cycle during raw PM acquisition invalidates
the earlier reservation snapshot. The private borrower remains held through
framebuffer, PM and file cleanup.

The KAPI ABI is now rfc3. New modeset/core registration uses a new exported
accessor, while the legacy accessor refuses callback registration without
reading the old table. New registration requires a preflight callback. The
NVKMS export list retains the new entry point during linker garbage collection.
Patches 11 and 12 extend the immutable series to 12 patches and 54 tracked files.
Nine newly tracked baseline preimages match the official pinned upstream tag.

Current 72-case KASAN/lockdep run passes without diagnostics. All 72 cases also
pass on four-vCPU strict KCSAN, but PS/2 and clocksource-watchdog race reports
leave its diagnostic gate failed. These are unconfirmed upstream candidates,
not issue-ready reproductions on an unmodified upstream kernel. The first
KASAN attempt exposed an invalid lock order in the new contention test; the
corrected test uses a competing thread. All attempts are preserved.

ASAN/UBSAN callback checks and query/version negative controls pass. Stock-header
NVIDIA modules link, including the new inter-module accessor. The real NVIDIA
DRM object compiles with W=1 and the custom registry enabled. This does not
prove a full custom NVIDIA module link. No modules were installed or loaded.
Physical suspend/resume, failure recovery and callback registration concurrency
remain unvalidated. Runtime reset invalidation is still missing. The next
lifecycle audit must cover every suspend abort path before runtime use.

Exact evidence: `validation/nvidia-suspend-results.json`. Earlier endpoint
registry results describe the earlier 67-case checkpoint and do not cover
these new source changes. Hardware handoffs remain zero.


## Latest checkpoint: restore failure keeps handoff closed

NVIDIA patches 13 and 14 propagate the actual NVKMS display restoration result
through a new completion callback. The result is captured under nvkms_lock;
DRM only republishes after successful final nested resume. Failed restoration
quarantines the existing private endpoint through later PM cycles, because
NVKMS may have revoked the failed display device and an empty later device
list cannot prove recovery. A fresh driver device is required before handoff
publication is possible again. Automatic recovery from quarantine is not yet
implemented. This is new-feature correctness work, not a reproduced upstream
hardware bug.

The KAPI ABI is rfc4 and rejects rfc3/earlier. The new completion export also
prevents linking the new OS wrapper against an older NVKMS blob. The immutable
NVIDIA series now has 14 patches covering 55 files. The newly tracked nvkms.c
baseline matches the official pinned upstream tag. Existing v3 boot artifacts
are unchanged; nothing was installed or loaded.

New ASAN/UBSAN source-body tests cover 14 PCI/procfs PM control-flow scenarios
and NVKMS result/OS/KAPI forwarding, with explicit hardware/callback doubles.
Two negative controls detect swallowing a restoration failure or forwarding
success unconditionally. The procfs source still logs a per-device resume
error while returning NV_OK; real runtime reproduction and recovery/retry
integration remain outstanding. Do not file an issue based on these doubles.

The final kernel suite has 73 component cases. See
`validation/nvidia-resume-results.json` for exact final diagnostic gates,
current-source hashes and build scope. Its quarantine case deliberately logs
an expected publication refusal. Physical suspend/resume, bidirectional MUX
handoff, output/session continuity and avoided-copy acceptance remain untested.
All 44 system acceptance cases remain NOT_RUN.

Next independent compositor work is output-local rendering. Current TTY
composition, early import and import validation still use the startup GPU;
per-output feedback and rendering diagnostics must change consistently with
renderer selection. Context-safe UI/captures alone do not establish this.

