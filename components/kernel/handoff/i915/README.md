# Intel endpoint reservations

This is a local Linux 7.3.4 i915 RFC, not an upstream change or a physical
Advanced Optimus implementation. No new code has been installed or loaded.

## Lifetime and PM implementation

`i915_handoff.c` implements a private gate and a process-context endpoint
reservation API. The gate lives inside `drm_i915_private`, initialized before
DRM publication. The request retains a DRM reference, which preserves the
embedded allocation, and a separate borrower count protects display resources
that removal would otherwise tear down before final DRM release.

Acquisition checks the real primary file, device, master and authority epoch,
then records the lifecycle generation. PM resume occurs outside all admission
locks and without a borrower that removal could wait for. A second admission
rechecks authority and lifecycle generation. Only then does the non-resuming
Intel `intel_runtime_pm_get_if_active` acquire a tracked wakeref, followed by
the framebuffer reference and gate borrow. Failed acquisition fully unwinds.

Cleanup destroys the reserved framebuffer reference before releasing tracked
and external PM references, the extra file reference and the final borrow.
The DRM reference is released last. Both PM puts use asynchronous autosuspend;
the gate lock is not held during framebuffer destruction or driver cleanup.
Private-resource teardown cannot pass its drain until all these operations
have finished.

The patch initializes the gate during driver creation and retires/drains it
before `i915_driver_remove` enters unregister. Shutdown also retires first.
This ordering matters because i915 unregister disables PM/display resources
before DRM unplug. A normal DRM reference or unplug SRCU scope alone does not
protect those earlier resources.

System PM prepare refuses active borrowers with EBUSY instead of waiting for
potentially frozen completion workers. Successful prepare closes admission
and increments the lifecycle generation. Complete reopens a non-retired,
non-exhausted gate; a backup-suspend preparation error explicitly reopens it
before returning. A suspend/resume cycle during acquisition invalidates the
pre-resume generation even after admission has reopened. Exhaustion never
wraps. This is resource reservation, not evidence of hardware quiescence or
successful resume/presentation.

## Packaging and build

```
python /mnt/files/optimus-research/kernel-handoff/i915/package.py --apply
python /mnt/files/optimus-research/kernel-handoff/i915/verify.py
```

The packager checks the Linux source archive against the previously verified
kernel.org checksum and derives exact preimages from that archive. It applies
only to the disposable matching source tree recorded in `source-path.txt`.
Unexpected source contents and partially applied versions are rejected.
Patch 2 and its separate five-file manifest are under `kernel-handoff/patches`.
The original DRM master-epoch patch and its three-file manifest are unchanged.

The actual i915 sources were compiled and linked into `i915.o`, using the full
matching driver headers, W=1 and KCFLAGS=-Werror. This validates the real
private layout, callback hooks, Intel RPM API signatures and internal linkage.
It does not build or boot a complete replacement kernel or establish hardware
behavior. Build logs use `i915-endpoint-*-linked-driver-build.log`.

## Tests and limits

The runner compiles the helper bodies verbatim into the existing DRM KUnit
fixture, with real DRM master/file/ioctl behavior, framebuffer destructors,
PM usage counts, mutexes, completions and kernel threads. The i915 private
layout and Intel tracked-wakeref operations are boundary doubles. The full
driver-object build is a separate check against the actual layout/API.

Twelve additional cases cover:

- Balanced successful acquisition and failed external/tracked PM acquisition.
- Retirement, suspend/resume and master-generation changes during resume.
- Suspend refusal with live borrowers and reopening after completion.
- A real retirement thread blocked by two reservations until framebuffer
  destruction and PM cleanup complete on the final release.
- Mixed Intel/NVIDIA callback acquisition in both orders and partial unwind.
- Borrower/generation exhaustion without wraparound.

These are component integration tests, not actual i915 unbind, real system
suspend or a reproduced upstream bug. They do not satisfy the user's
requirement for a real upstream-bug reproduction before issue/PR submission.
No upstream bug is asserted or submitted from these test doubles.

Real reset/session/unbind interaction testing, provider publication/lookup,
firmware peer grouping, capability generations and operations rechecking
admission remain. The helper has no external switching UAPI, no exported
actuator and no PRE/SWITCH/POST calls. Retaining an FB does not pin it for a
new scanout or prove that an old scanout has drained. Intel PSR/AUX/panel
sequencing, firmware recovery and first presentation still need a real paired
hardware provider. Terminal drain can remain blocked by an unresolved holder;
no timeout is used as permission to destroy its resources.

## Reviewed results

- UML/KASAN/lockdep: 59/59 cases pass with no diagnostic markers.
- Four-vCPU strict KCSAN/lockdep: 59/59 pass; six PS/2 and clocksource reports
  leave the diagnostic gate at exit 3. This is not a clean KCSAN result.
- Full actual i915 driver-object link: PASS with W=1 and KCFLAGS=-Werror.
- Five-file patch round-trip/current-source equivalence: PASS.
- Checkpatch: zero errors/checks; one MAINTAINERS new-file warning. Existing
  drivers/gpu/drm/i915/ coverage already matches the new files.

Current source hashes, object hash, exact result manifests and scope are in
`validation/i915-endpoint-results.json`. Results use the
`dmux-intel-endpoint-reviewed-*` prefix. Earlier runs are preserved. PM=y is
explicit in both test configurations and was enabled in both reviewed kernels.
