# Dynamic display switching: tests and error handling

Prepared 15 November 2026. Required companion to the upstream implementation plan.

Status: test specifications for a feature that does not yet exist in this workspace. No kernel changes, hardware fault injection, MUX switching, or panic-producing tests have been run. Passing these tests would reduce risk, not prove absence of every possible kernel or firmware fault.

The [machine-readable case register](./test-cases.csv) contains all 44 cases, initialized to NOT_RUN with empty evidence fields.

## 1. Safety properties that implementation must preserve

1. A physical panel has one coordinated route owner. Ownership changes only through the defined handoff operation. Never allow two drivers to independently enable conflicting routes.
2. Every request is validated against current capabilities, object lifetime, session authority, display topology and supported mode before destructive work. Recheck state under the appropriate synchronization before committing.
3. Modeset TEST_ONLY requests are side-effect free: no firmware switch, backlight change, runtime ownership change or output disable. Capability rejection leaves the active route untouched.
4. Pins and references cover all objects used by asynchronous work, including buffers, DRM state and devices. Teardown first prevents new work, then synchronizes callbacks and releases references in dependency order. Never free scanout memory merely because a userspace deadline expired.
5. Acquire runtime PM references before touching powered-down hardware, handle acquisition failure, and release every acquired reference exactly once. Do not hold the display GPU awake after a completed transition unless another legitimate user needs it.
6. Use DRM locking and established deadlock retry conventions. Document lock dependencies across the new coordinator, modeset, firmware, workqueue and PM paths. Never wait for a completion while holding a lock required by that completion.
7. Every transition has a unique generation and explicit phase. Late, duplicate or out-of-order events cannot complete a later transition or access destroyed state. Hardware completion after cancellation is reconciled, not silently discarded.
8. Expected unsupported input, missing hardware, allocation failure and timeout return errors through the contract. They must not trigger BUG(), BUG_ON(), panic(), assertions or WARN_ON() as normal error handling. Unexpected invariant failures remain diagnosable and block release.
9. A timeout stops waiting; it does not prove that a firmware operation stopped. Do not start inverse hardware work until completion, cancellation or an authoritative recovery path establishes that it is safe. If the underlying call cannot be bounded or recovered, do not advertise that transition as generally supported.
10. The kernel enforces access, lifetime and hardware correctness even when userspace is buggy or privileged. Niri's checks are additional policy, not the only protection.

KMS atomic-state lifetime and locking must follow [DRM documentation](https://docs.kernel.org/gpu/drm-kms.html), rather than an independent lock scheme invented solely for this feature.

## 2. Error contract and recovery

The names below are semantic categories. Exact errno values and event layouts must be agreed in upstream ABI review; do not freeze an ABI from this document.

| Failure point | Required handling | Permitted outcome |
| --- | --- | --- |
| Invalid request, unsupported panel or lost authority before start | Reject; release temporary resources; perform no route operation | Original route remains stable |
| Target allocation, PM resume, import or mode validation fails | Unwind only acquired resources; leave source enabled | Original route remains stable |
| Source preparation fails before actuation | Restore source state using valid device/PM references | Original route stable or explicit degraded state |
| Actuation fails with route confirmed unchanged | Restore source; terminate transaction; report original cause | Original route stable |
| Actuation times out or route is unknown | Stop automatic switching; serialize recovery; retain required references until hardware access is quiesced | Pending reconciliation or explicit degraded state |
| Target modeset, link training or first presentation fails after route moved | Query actual route; attempt one coordinated rollback only when no operation remains in flight and source is usable | Source restored or explicit degraded state |
| Source disappears after route moved | Keep working target if verified; do not roll back to a missing device | Target stable or degraded state |
| Rollback fails | Open circuit breaker; stop further automatic attempts; report route and recovery limits | Explicit degraded state; no retry loop |
| Compositor exits or loses DRM ownership | Execute kernel-defined cleanup/reconciliation; never depend on a userspace callback to release locks or references | Documented fallback or stable recoverable ownership |
| Suspend begins during transition | Serialize at defined cancellation/settlement boundary; do not enter PM teardown with untracked in-flight access | Transition safely settled, deferred or suspend refused through existing PM semantics |

Recovery has its own timeout and lifetime rules. A display failure is not automatically a reason to reset the GPU, unload modules or power-cycle devices. Such actions can affect unrelated workloads and need existing driver recovery mechanisms. Do not recursively retry from the recovery path. Re-enabling automatic switching requires explicit user action or a documented, tested recovery criterion.

For rollback, restore only state whose devices and capabilities are still valid. Preserve source, target, phase, generation, original error, recovery error, and actual observed route in diagnostics. Rate-limit recurring logs. Do not claim a recovered route before a successful presentation confirms it.

## 3. Harnesses and test boundaries

- KUnit: pure state-machine, validation, lifetime accounting and fake driver operations in the kernel coordinator. Add deterministic failure at each preparation, actuation and completion boundary. [KUnit documentation](https://docs.kernel.org/dev-tools/kunit/index.html).
- Rust unit/property tests: niri/Smithay policy, logical-output mapping, event reordering and resource ownership against fake KMS/renderer interfaces. Generate reproducible traces with recorded seeds and minimize failures.
- DRM/IGT integration: accepted UAPI behavior, permissions, TEST_ONLY, events, concurrent users and kernel failure hooks. VKMS or a purpose-built fake backend can exercise contract behavior but cannot validate physical MUX hardware.
- Dedicated hardware integration: real NVIDIA plus Intel handoff, firmware behavior, backlight, panel retention, links and presentation. Mock success is never substituted for this evidence.
- Debug kernels: separate configurations as supported for KASAN, KCSAN, lockdep and reference/leak debugging. Verify instrumentation coverage of the NVIDIA module; compiling an instrumented kernel alone does not prove all module accesses are instrumented. KASAN detects memory errors, not firmware correctness. [KASAN documentation](https://docs.kernel.org/dev-tools/kasan.html).

Hardware tests use a separate test installation with an independent control/logging path where available. Collect persistent crash logs through supported pstore or kdump facilities. This is lab preparation, not a change to the user's current machine. Warning-to-panic test configurations are separate from normal robustness runs: an intentional panic on a detected warning is a failure signal, not fault recovery.

## 4. Concrete cases

Every case records build/driver/firmware versions, topology, direction, phase, request generation, injected fault, observed route, resource-accounting delta, kernel diagnostics and recovery result. Run direction-sensitive cases for both Intel-to-NVIDIA and NVIDIA-to-Intel. Tests that cannot run are SKIP with a reason, never PASS.

### Validation and ABI

| ID | Setup or action | Required assertion |
| --- | --- | --- |
| V01 | Request switching on muxless or unsupported firmware | Rejection before source disable; zero actuation calls |
| V02 | Supply invalid, removed or unrelated connector/MUX identities | Rejection; no stale dereference or cross-panel actuation |
| V03 | Submit malformed sizes, flags, reserved fields and object relationships in the accepted UAPI | Contract-correct rejection; no out-of-bounds access or side effects |
| V04 | Request unsupported target mode, modifier or route combination | Validation fails with source still presenting |
| V05 | Submit TEST_ONLY for valid and invalid handoffs | No physical operation, backlight change or lasting state mutation |
| V06 | Request without active-session authority, including ownership lost between validation and commit | Access denied or safely aborted at the defined boundary |
| V07 | Request current route repeatedly | Defined no-op or rejection; no firmware switch or state leak |
| V08 | Replace topology between validation and execution | Generation/state revalidated; stale transaction cannot act |

### Failure injection and resource lifetime

| ID | Setup or action | Required assertion |
| --- | --- | --- |
| F01 | Fail each allocation in succession | Correct unwind of acquired resources; source remains valid where actuation has not happened |
| F02 | Fail target runtime resume | No access to suspended target; balanced PM references |
| F03 | Fail buffer import or target framebuffer creation | Source untouched; no leaked DMA-BUF, framebuffer or mapping |
| F04 | Fail source preparation | No actuation; restore or explicitly report source state |
| F05 | Firmware returns failure and route query confirms source | Restore source; preserve firmware error; terminate request |
| F06 | Firmware returns success but physical route query disagrees | Do not report success; reconcile or recover |
| F07 | Actuation never completes within the observation deadline | No inverse actuation races; bounded observer; retain live ownership until safe quiescence/recovery |
| F08 | Target AUX or link training fails after switch | Coordinated rollback only if safe; otherwise explicit degraded state |
| F09 | Target atomic commit fails | No successful-handoff event; old resources retained until unused; bounded recovery |
| F10 | Target presentation event is lost or late | Deadline and reconciliation; late event cannot complete another transaction |
| F11 | Rollback itself fails | Circuit breaker opens; no recursive retries; original and rollback errors both retained |
| F12 | Destroy a client buffer while GPU work or scanout still references it | Lifetime protected through completion; exactly-once release; no use-after-free |
| F13 | Remove a device or begin driver teardown at every async phase | New work rejected; callbacks drained safely; no deadlock or stale object access |
| F14 | PM acquisition fails midway after other references succeed | Partial unwind balanced; no double put or access after suspend |

### Concurrency and recovery

| ID | Setup or action | Required assertion |
| --- | --- | --- |
| C01 | Two same-direction requests arrive together | Serialization/coalescing follows contract; one physical transition |
| C02 | Opposite requests arrive together | No conflicting actuation; second request rejected/deferred until safe |
| C03 | Deliver duplicate, reordered and old-generation completion events | Current phase unchanged by stale events; no duplicate cleanup |
| C04 | Trigger suspend/resume at each handoff phase | Defined settlement; no PM/firmware lock cycle or resume with assumed stale route |
| C05 | Switch VT or revoke DRM ownership at each phase | Correct access transition and safe kernel cleanup |
| C06 | Kill niri before actuation, during actuation and after target modeset | Kernel operation does not depend on dead client; subsequent session can recover ownership |
| C07 | Change lid state, plug/unplug monitors or change output mode during handoff | One serialized state evolution; unrelated outputs preserved |
| C08 | Induce DRM deadlock-retry conditions | Follow normal retry protocol without repeating physical side effects |
| C09 | Start teardown while completion worker is waiting for a lock | Work cancellation/draining has no dependency cycle |
| C10 | Queue rapid repeated toggles | Bounded queue and references; rate limiting; no memory growth or switch oscillation |

### Desktop, locality and power

| ID | Setup or action | Required assertion |
| --- | --- | --- |
| D01 | Switch while windows occupy multiple workspaces | Logical output identity, positions, focus and client processes preserved |
| D02 | Switch while locked or while locking | No unlocked frame exposed; lock state remains effective |
| D03 | NVIDIA fullscreen workload on NVIDIA route | Confirm direct scanout when eligible, otherwise NVIDIA-local composition |
| D04 | Add notification/overlay over the fullscreen workload | Correct local composition fallback; no unnecessary reverse switch |
| D05 | Start/stop PipeWire capture and screenshots through transition | Valid frames or defined temporary interruption; correct lifetime and synchronization |
| D06 | Keep old client buffers after feedback update | Supported import/fallback remains correct; no forced invalid GPU/context migration |
| D07 | Exercise VRR, scaling, color processing and incompatible modifiers | Correct supported output or explicit fallback; no broken scanout |
| D08 | Finish workload with no remaining NVIDIA users | Release switch-owned resources; runtime PM eligibility returns to baseline |
| D09 | Keep NVIDIA external output/audio or another NVIDIA client active | GPU remains usable; no forced power-off |
| D10 | Alternate short fullscreen bursts | Hysteresis prevents repeated switching; failed transitions apply backoff |
| D11 | Use EC backlight, different backlight ranges and missing target backlight | Preserve normalized brightness where supported; no invalid writes or divide-by-zero |
| D12 | Fail optional retained-frame/PSR support | Refuse seamless mode or use explicitly supported blanking mode; no unsupported sequence |

## 5. Required test execution and release gates

1. In CI, execute every V/F/C case supported by deterministic fake backends on each change to the coordinator or driver contract. Assert transition ordering, cleanup and outstanding reference counts, not just the returned error.
2. Generate event traces across all phases using fixed regression seeds plus recorded randomized seeds. Include success, interruption, completion after timeout, rollback and teardown. Require coverage of each state transition and each error-unwind edge.
3. Run integration tests on instrumented kernels, with separate race and memory-safety runs where tool combinations are unsupported. Any new OOPS, BUG, KASAN/KCSAN/lockdep report, hung task, unexpected WARN or unexplained GPU reset blocks release, even if the panel recovers.
4. On each supported hardware/driver/firmware baseline, initially require at least 1,000 completed round trips and 100 suspend/resume cycles, plus phase-specific failure runs and an eight-hour mixed-workload soak. These are proposed minimum regression budgets, not statistical proof of safety; maintainers can increase them based on failures and hardware variation.
5. Derive transition, observer and recovery deadlines from the driver contract and hardware measurements. Check elapsed time against those budgets. A fixed shell sleep does not establish completion, and a userspace timeout cannot bound a driver blocked indefinitely in firmware.
6. Count PM references, retained buffers, descriptors and transaction objects across batches. Verify stable post-idle accounting against a warmed baseline. Explain caches separately from leaks. Require a successful normal operation after each recoverable fault.
7. Do not enable automatic switching by default until manual switching, failure recovery, lockscreen behavior and rendering-locality cases pass. Unsupported capability paths remain disabled. A single tested laptop is not sufficient evidence for unrestricted enablement across vendors.

The test runner must distinguish PASS, FAIL, SKIP, TIMEOUT and INFRASTRUCTURE_ERROR. Timeout or missing logs cannot be treated as success. A hung kernel may prevent the host runner from completing, so an external observer records the failure; it does not attempt blind concurrent MUX commands to rescue the machine.

## 6. Implementation deliverables

- A documented transaction state machine with invariants and permitted cancellation boundaries.
- Driver fault hooks restricted to test/debug builds and using existing injection infrastructure where applicable, rather than broad production control interfaces.
- KUnit tests for kernel coordination and Rust tests for compositor state/policy.
- IGT/UAPI tests aligned with the accepted interface and a separate real-hardware test harness.
- A result manifest containing exact builds, capability coverage, case outcomes, seeds, diagnostic reports and known limitations.
- A recovery guide that differentiates userspace failure, a wedged display pipeline, GPU reset and kernel failure.

No executable feature tests are claimed yet. They must attach to real implementation interfaces as those land; a standalone mock program that simply implements the desired outcomes would not validate the driver or niri.


## NVIDIA PM lifecycle acceptance additions for C04

The existing C04 system case must additionally validate both PCI and procfs
suspend abort paths on the actual driver. A refused preflight must have zero
hardware suspend calls; successful recovery must balance nested callbacks;
failed RM resume must retain closed admission. Failed NVKMS display restoration
must keep the old endpoint quarantined through subsequent PM cycles, including
an empty device list. A fresh successful driver probe is required for new
publication until explicit recovery is implemented. Inspect actual route and
first presentation after recovery, rather than treating callback counts as
hardware state. These remain NOT_RUN hardware requirements. The 73-case kernel
suite and source-extraction PM tests are component evidence only.
