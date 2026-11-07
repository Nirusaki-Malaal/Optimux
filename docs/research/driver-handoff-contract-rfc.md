# Coordinated display handoff: driver contract draft

Local design draft, 15 November 2026. This is not an accepted DRM API, a kernel patch, or proof that the laptop supports every operation below. No ioctl numbers are allocated here.

## Source evidence and present barrier

The matching NVIDIA open source contains real switch operations:

- `src/nvidia-modeset/interface/nvkms-api.h:4142` defines PRE, SWITCH and POST, selected using a per-open device handle and a display ID.
- `src/nvidia-modeset/src/nvkms.c:4154` dispatches those operations only after per-open display lookup and sub-owner-or-better permission checks. A DRM connector ID cannot be substituted for that handle/display pair.
- The baseline `src/nvidia-modeset/src/nvkms-rm.c:5588` initializes dynamic MUX capability using a hard-coded ACPI/display mapping. The local patch series replaces that mapping with verified native discovery and preserves exact ACPI panel identity. The v3 hardware boot now verifies initialized capability on display 0x2000, with the observed route integrated. Merely finding two eDP connectors would not establish this.
- `src/nvidia-modeset/src/nvkms-rm.c:5750` invokes the firmware switch, sleeps 100 ms for AUX settling, and can trigger DP link processing. Its Boolean return is not evidence of a frame presented by the other driver. A compositor deadline cannot cancel an operation already executing in firmware.
- No actuator bridge was found in the baseline `kernel-open/nvidia-drm` connector/driver or NVKMS KAPI header. The local KAPI bridge observes initialized capability and route only. The NVKMS interface alone supplies neither paired Intel coordination nor a shared DRM transaction.

Source baseline: [NVIDIA 620.70.06](https://github.com/NVIDIA/open-gpu-kernel-modules/tree/620.70.06). These paths and lines were checked against the installed source at `/usr/src/nvidia-620.70.06`. The relevant public [NVKMS switch dispatcher](https://github.com/NVIDIA/open-gpu-kernel-modules/blob/620.70.06/src/nvidia-modeset/src/nvkms.c#L4154) and [RM implementation](https://github.com/NVIDIA/open-gpu-kernel-modules/blob/620.70.06/src/nvidia-modeset/src/nvkms-rm.c#L5588) are implementation evidence, not a proposed userspace dependency.

## Ownership and discovery

Use one kernel-owned panel-route group with references to both DRM devices and their connector endpoints. The group must originate from validated firmware/platform identification, not EDID similarity or connector naming. Each discovery snapshot has a generation. Disconnect, rebind, resume, GPU reset, or topology change invalidates old generations.

Report independently: physical switching, retained-frame operation, supported direction, mode/color constraints, asynchronous completion, reliable route query, and bounded recovery. Retained-frame support must not be inferred from successful blanking switches. Unknown or absent capabilities leave actuation disabled.

The authority for a switch must own both endpoints. DRM lease and master/session access need explicit design across devices. Opening the NVIDIA render node is not authority to reroute the panel. Reject split ownership before acquiring resources or calling firmware.

## Transaction and lifetime requirements

The backend owns a transaction independently of the initiating userspace task. Bind completions to transaction ID, operation ID, topology generation and endpoint references. One in-flight operation per group; a timeout changes observation state, not hardware ownership or operation completion.

1. Validate authority, endpoints, target mode and capability generation without side effects. An equivalent of TEST_ONLY must never invoke firmware PRE/SWITCH/POST.
2. Acquire both device references and runtime-PM references. Pin the current scanout and a prepared destination framebuffer. Do not release either because a userspace timer expired.
3. Prepare destination resources and execute required firmware PRE according to the jointly validated driver sequence. The Intel PSR/AUX/link ownership sequence is an unresolved dependency, not something the compositor can guess from NVIDIA function names.
4. Establish source quiescence using driver completion/fence evidence. Do not equate a returned disable request, udev event, or DPMS request with drained scanout DMA.
5. Perform the physical switch through its owning driver. Report the actual result separately from connector hotplug. Do not start recovery concurrently with an unresolved switch.
6. Observe the target route before any destination AUX work or POST. Train/enable the destination through the paired driver contract. Complete POST at its required position in that validated sequence. The order relative to link enable must be settled with both driver implementations before an actuator is connected.
7. Recheck target route state and confirm successful first presentation. Only then commit logical route ownership and release source resources after their final fence/lifetime requirements have completed.

The PRE/SWITCH/POST API is insufficient to settle steps 3, 4 and 6 by itself. This draft deliberately leaves those ordering requirements unresolved instead of treating a plausible sequence as validated hardware behavior.

## Concurrency and failures

Use a per-group serialization lock and an asynchronous worker. Never hold a spinlock across RM, firmware, link training, or sleeping operations. Do not hold both devices' modeset locks across arbitrary firmware calls. Use standard DRM atomic locking/backoff rules for the parts that require them, with an explicit published lock order for driver/group/PM interactions.

- Before physical switch: unwind only after each started operation reports quiescence and device resources remain valid.
- Switch timeout: mark outcome unknown; keep resources and suppress automatic retries. Query/reconcile after the operation completes. If a driver cannot prove completion or cancel safely, recovery is blocked.
- Destination presentation failure: rollback at most once, after determining the physical route and confirming no pending operation can still write hardware. Rollback itself is a full driver operation with distinct identifiers.
- Failed rollback or unknown route: stop automatic switching, retain required references, preserve diagnostics and require a defined recovery action. Do not falsely report the source route restored.
- Session revoke, suspend or GPU reset: invalidate userspace tokens, serialize against the worker and drain using driver-owned lifetime rules. File close does not permit free of resources used by an unresolved hardware operation.
- Connector disappearance: preserve logical panel state in the compositor while the kernel resolves the transaction. Never dereference an endpoint removed from the topology without held references.

If firmware has no bounded completion/cancellation and no reliable recovery query, the generic coordinator cannot manufacture these guarantees. Such a platform must remain unsupported for automatic handoff.

## Acceptance tests before niri actuation

KUnit fake-driver tests must check generation mismatch, split authority, TEST_ONLY without side effects, concurrent requests, every phase failure, late callbacks after timeout, worker teardown and ref/PM balance. Include completion-after-revoke and completion-after-rollback-request races. Use lockdep, KASAN, KCSAN and allocation fault injection on the test kernel. Model-test passes do not replace these tests.

IGT must exercise real endpoint authority, atomic validation, event ordering, lease/revoke behavior and first-presentation confirmation. Hardware soak runs must verify both switch directions, capture/lockscreen/VRR behavior, suspend and power management with a recovery console available. Require evidence of GPU-local composition or direct scanout and measured avoided transfers; route switching alone does not prove the PRIME copy overhead was removed.

The local implementation now includes an isolated Linux workqueue transaction core in `kernel-handoff/core`, with no hardware provider or actuator. Its first 14 KUnit cases pass in a separate UML kernel with KASAN, lockdep, atomic-sleep and work-object debugging enabled. These tests exercise real kernel synchronization with fake paired-driver operations. They do not establish real DRM authority, Intel panel quiescence, firmware completion, physical switching or recovery. A four-vCPU strict KCSAN run also passes the 14 coordinator cases, but its raw log contains three baseline Linux PS/2/clocksource reports, so it is not a clean whole-kernel sanitizer result. Allocation-failure coverage remains unexecuted; see `kernel-handoff/README.md` and the exact validation logs. Kernel 7.3.4-arch1-2 matches the installed headers. The user booted the local v3 discovery/initialization image; all four loaded module ELF build IDs match its manifest. The kernel reports `NVKMS dynamic MUX initialized for display 0x00002000; observed route integrated; coordinated DRM handoff not implemented`. Intel eDP remains enabled. This establishes initialization, not retained-frame support, a safe switching sequence, or first presentation on NVIDIA. See `validation/discovery-diagnostic-v3-summary.md`.


## Implemented generic authority boundary

The local kernel prototype now includes dmux_drm.c and a matching DRM-core
master-epoch RFC. It retains both primary files/devices/masters, rejects split
or leased authority, and uses nonblocking guarded admission under real master
mutexes and unplug SRCU scopes. Core master epochs detect same-object
DROP_MASTER/SET_MASTER even without a driver callback. Counter exhaustion fails
closed; a stock kernel without the RFC returns EOPNOTSUPP. This is a local API
proposal, not upstream acceptance. See kernel-handoff/drm-integration.md.

The final suite contains 25 kernel cases, including real DRM master ioctls and
a concurrent drop thread. These use test DRM devices, not the laptop's physical
GPU drivers. Final source hashes, results and raw diagnostics are recorded with
dmux-drm-final-kasan and dmux-drm-final-kcsan prefixes. Driver-private lifetime,
revoke/reset/unbind integration and retained-frame sequencing still prevent
registration of a real capable hardware provider. No ioctl or actuator is
exposed by the ownership helper.
