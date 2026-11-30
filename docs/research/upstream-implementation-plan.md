# Upstream implementation plan: dynamic display switching for niri

Prepared 15 November 2026. This is a proposed engineering plan, not an accepted upstream design or a claim of NVIDIA Advanced Optimus certification.

## Delivery workflow from 21 November 2026

This section controls the remaining implementation workflow. The detailed
milestones below retain the full feature scope. The latest observed software
checkpoint is in CURRENT_STATE.md. The hardware switching count is zero.

### Chunk 1. Complete the kernel handoff and recovery path

Implement the connected PHN16 provider, presentation evidence, abort,
rollback, reset retirement, suspend/unbind invalidation and resource
ownership paths. Review the existing source as one system before extending
it. Resolve ordering inconsistencies across Intel, NVIDIA and the provider.

Deliver a kernel entry point capable of a complete manual transaction,
with an explicit result and recoverable failure state. Validate with one
affected x86 build, the relevant NVKMS host tests, the kernel component
suite and patch-series verification after the source batch settles.
Hardware-dependent behavior remains pending until chunk 3 supplies evidence.

Dependency to surface early. The diagnostic boot and real firmware sequence
need administrator access and a controlled boot. The currently running
modules do not contain the staged changes. Prepare installable artifacts
and exact recovery steps during this chunk. Obtain the required user action
before disruptive boot or display operations. Continue source integration
while access is pending.

### Chunk 2. Connect the kernel interface and niri session

Implement the experimental request/status/event interface, its typed
userspace access and niri caller together. Include ownership checks,
generation changes, pending completion, compositor exit and failure events.
Connect the existing logical-output continuity and output-local renderer
work to actual handoff events. Preserve windows, input, capture and feedback
through a transition.

Deliver a usable manual switch command in the running-session path.
Validate affected interface and compositor paths and the existing renderer
regression suite once the integration batch is ready. Clearly identify
the experimental interface and pending hardware checks.

### Chunk 3. Prove manual switching on the laptop

Build and stage the matching kernel and NVIDIA components. Boot the
diagnostic configuration under the authorized controlled procedure.
Confirm same-boot panel pairing, exercise both physical routes and verify
the expected image, backlight and session continuity. Diagnose failures,
fix the affected connected path and rerun the relevant hardware cases.

Deliver recorded bidirectional handoffs with timing and recovery evidence,
plus the applicable failure, suspend/resume and removal results from
test-and-error-handling-spec.md. Real hardware evidence is required to
close this chunk. Hardware findings can require changes to chunks 1 and 2.

### Deferred chunk 4. Automatic switching and measured acceptance

Begin policy design after bidirectional manual switching preserves the
live niri session on the laptop. Connect workload policy to that verified path. Implement hysteresis,
cooldown, user override and failure suppression together with output-local
rendering and capture behavior. Measure cross-GPU transfers, frame timing
and power on both routes using reproducible workloads.

Deliver automatic session-preserving switching and evidence for avoided
offload transfers. Execute the applicable remaining system acceptance cases
and record unresolved items. Completion requires the original objective.

### Batch execution

Implement a complete connected chunk before broad testing, using targeted
compile checks where they resolve an implementation uncertainty. Start
independent builds asynchronously, work on independent code and collect
results using their live handles. Keep existing caches. Use one compact
checkpoint per chunk or meaningful blocker. Re-run affected validation
after fixes. Package source patches after the batch settles.

## 1. Define the feature correctly

A MUX is a physical multiplexer selecting which GPU drives a display. MUX switching is the act of changing that route. A conventional laptop MUX setting often changes it at reboot or session restart, but the term MUX does not inherently mean reboot-only.

Advanced Optimus is NVIDIA's product combining a dynamic display switch, compatible firmware and panel behavior, and automatic GPU/display policy. It switches the internal display's owner during the existing session according to workload, so NVIDIA-rendered content can reach the panel without passing through the integrated GPU. A runtime MUX toggle demonstrates part of that mechanism. It does not by itself implement workload policy, preserve all desktop state, move composition, establish power savings, or reproduce the complete branded feature. Automatic dynamic switching is not exclusive to NVIDIA as an architectural concept. [NVIDIA description](https://www.nvidia.com/en-gb/geforce/news/rtx-laptops-advanced-optimus/).

Traditional Optimus render offload leaves the panel on the integrated GPU. PRIME variables, DMA-BUF exchange, and explicit synchronization do not themselves change physical routing. A dynamic handoff does not migrate the application's existing Vulkan device or OpenGL context. Session preservation also does not mean a guaranteed invisible transition: display blanking must be measured and the supported transition quality documented.

The project's precise goal is: implement upstream dynamic display handoff on capable hardware, preserve a running niri session, support automatic policy, and avoid unnecessary cross-GPU presentation for NVIDIA workloads on a NVIDIA-driven panel.

## 2. Current baseline and ownership

The earlier research identified NVIDIA-open 620.70.06, i915, niri 26.04, and a PHN16-71 with its panel currently driven by Intel. NVIDIA exposes MUX operations in NVKMS/RM, but its version-matched README still lists automatic Wayland display switching as unsupported. [NVIDIA known issues](https://download.nvidia.com/XFree86/Linux-x86_64/620.70.06/README/wayland-issues.html).

This spans separate upstreams:

| Repository or component | Responsibility |
| --- | --- |
| Linux DRM core | Public discovery and coordinated handoff contract, access control, recovery semantics |
| Intel i915/xe, later AMD | Source/target display preparation, panel retention where supported, AUX and link ownership |
| NVIDIA open-gpu-kernel-modules | NVIDIA-side capability discovery and handoff implementation, nvidia-drm integration |
| NVIDIA firmware/userspace maintainers | Confirm existing controls and required firmware behavior; resolve any functionality unavailable in open source |
| Rust DRM bindings and Smithay | Typed interface access, transition events, multi-GPU rendering and feedback support |
| niri | Logical display continuity, presentation, rendering locality, user controls and automatic policy |
| IGT and compositor test suites | Kernel contract, integration and regression tests |

NVIDIA's open modules are maintained outside the mainline Linux tree. Contributing to NVIDIA's repository is different from merging a driver into Linux. A generic interface is the proposed route for maintainable vendor-neutral compositor support. Calling NVIDIA's private interface directly from niri is technically a different possible architecture, but is outside this plan.

## 3. Milestone A: capability and baseline evidence

Deliver a reproducible hardware report and a baseline trace before changing display ownership.

- Confirm actual dynamic-switch support from platform documentation and firmware interfaces, including the ACPI identity of the panel and both GPU routes. Do not infer support solely from two eDP connectors or a BIOS discrete-mode option.
- Audit the exact NVIDIA release's mapping, initialization, state-query and switch structures. Use matching driver headers instead of copied ABI layouts or guessed constants.
- Record supported panel modes and formats, VRR, backlight ownership, PSR capability and limitations, and connector/device identity. Preserve identity independently of enumeration order and connector names.
- Establish hybrid and, where available, firmware-selected discrete-mode baselines using the same workload, resolution, refresh, power settings, and thermal conditions.
- Trace which GPU renders the client, which renders composition, which drives scanout, whether direct scanout is active, and what measurements of memory transfer are actually available.

Acceptance: unambiguous route identity and a documented capability result. Unsupported firmware stops hardware switching work for that platform; rendering-locality work can still proceed independently. No generic Linux patch can create a missing hardware route or undocumented firmware behavior.

## 4. Milestone B: agree on the kernel contract

Prepare an RFC for DRM, NVIDIA, Intel, Smithay and niri maintainers. No message or submission has been sent as part of this plan.

The contract must represent a physical display with alternate GPU routes and expose supported handoff behavior. Required semantics include discovery while a route is inactive, access tied to the active display session, explicit completion, bounded failure, cancellation boundaries, ownership after failure, and recovery after compositor exit. Include stable pairing, mode/format discovery, backlight handling, external-MUX extensibility and device removal.

Do not settle property names in niri before maintainer agreement. The historical connector-property RFC and later sysfs-arming discussion are design inputs, not accepted ABI. [NVIDIA XDC presentation](https://indico.freedesktop.org/event/6/contributions/297/attachments/193/267/Mux_presentation_XDC_2024.pdf), [Display/KMS meeting report](https://melissawen.github.io/blog/2024/11/19/summary-display-kms-meeting-xdc2024).

Cross-device atomicity must be explicit. Existing atomic KMS requests target one DRM device. Define an ordered source/target handoff with kernel-enforced route exclusivity, rather than describing two independent commits as one atomic transaction. Decide which component owns rollback at each stage and how the compositor learns the final route.

Acceptance: reviewable documentation, reference userspace and test strategy, with maintainers agreeing on the transaction model before the compositor depends on its ABI. Keep experimental interfaces clearly experimental until accepted.

## 5. Milestone C: implement drivers and reliable manual handoff

Implement source and target preparation, MUX actuation, route verification, target link training and modesetting, and cleanup. Integrate NVIDIA's existing controls through its display stack and nvidia-drm; validate interactions with existing modeset locks and firmware state. Correct hardware discovery before enabling the feature broadly.

On the Intel side, coordinate panel release with target acquisition. Where a retained-frame/PSR handoff is supported, define how panel state survives the transfer. Where it is not supported, advertise a blanking handoff explicitly. PSR must not be assumed mandatory for every functional runtime switch, nor assumed available merely because the panel advertises it.

Exercise individual failures: source preparation, firmware switch, route verification, link training, target commit and first presentation. Re-read actual state after errors. A successful firmware return is insufficient evidence that pixels reached the panel. If rollback fails, report degraded state and preserve an accessible recovery route where possible.

Acceptance: repeated bidirectional manual switching, correct display state, documented blank duration, no session restart, and a defined recovery outcome for each injected failure. Use hardware integration tests for physical behavior; mocks cannot prove signal routing or PSR continuity.

## 6. Milestone D: prepare rendering locality independently

This work can begin before the kernel ABI is finalized, using fixed displays attached to different GPUs.

Niri currently uses a startup primary render node. Introduce explicit per-output composition-device selection, preferably keeping a stable default renderer for general operations while using the output GPU for that output's composition. Do not implement this by assigning a new value to `primary_render_node` alone. [Inspected niri backend](https://github.com/niri-wm/niri/blob/v26.04/src/backend/tty.rs).

Audit renderer-specific textures, scene snapshots, offscreen effects, cursor resources, screenshot and PipeWire paths, imported buffers and their lifetimes. Reimport or rebuild resources on the selected renderer. Keep the old resources until outstanding rendering and scanout references complete. Preserve explicit synchronization and buffer-release semantics.

Validate NVIDIA-local fullscreen direct scanout separately. Review niri's cross-GPU linear-modifier restriction without deleting it globally. Advertise formats based on valid scanout and fallback composition paths. Update per-surface DMA-BUF feedback within protocol guarantees; do not assume all clients reallocate or change rendering GPUs. Test existing buffers throughout a route change.

Acceptance: local composition and direct scanout work on static multi-GPU outputs; overlays and capture have correct fallbacks; no regressions on Intel/AMD or unsupported NVIDIA systems. Prove the absence of unnecessary full-frame cross-GPU composition/presentation for the target workload. Other-GPU clients can still require cross-GPU access, so zero traffic for the entire desktop is not a valid universal requirement.

## 7. Milestone E: integrate the handoff into niri

Add typed KMS support in the appropriate Rust DRM/Smithay layer, then add a niri transition controller. The following names describe internal proposed states, not kernel ABI:

```text
Stable(route A)
  -> Validate target and retain GPU availability
  -> Prepare target resources and preserve logical output state
  -> Execute coordinated kernel handoff
  -> Wait for target modeset and first completed presentation
  -> Publish final route, refresh feedback, retire old resources
  -> Stable(route B)

Failure -> Query actual route -> Roll back or report degraded state
```

Maintain a logical panel identity across Intel eDP and NVIDIA eDP routes. Preserve workspace assignments, focused windows, scale, transform, mode preference, color settings, VRR policy, backlight level, and lock state. Do not expose the old and new routes as two simultaneous desktop displays or move windows away during the temporary gap.

Serialize switching with output reconfiguration, VT ownership, suspend, lid policy and hotplug. Defer incompatible operations rather than allowing independent controllers to race. Treat capture and direct scanout eligibility as dynamic. Keep transitions asynchronous so firmware delays do not block the compositor event loop. Reconcile actual hardware state after resume or a lost event.

Acceptance: explicit user-driven switching succeeds with unchanged compositor/client processes, preserved desktop state and correct capture/lock behavior. Session continuity is checked separately from visual transition quality.

## 8. Milestone F: implement automatic policy

Add user-selectable automatic, prefer-integrated and prefer-discrete policies for capable panels, with capability/error reporting. Configuration syntax remains open for niri review.

Initially trigger automatic switching for a sustained fullscreen workload whose buffers and rendering device favor the alternate route. Include power preference and actual direct-scanout feasibility. Treat buffer provenance as evidence requiring driver-aware validation; DMA-BUF advertisement or an application's environment variables alone do not guarantee physical residency.

Use configurable or measured dwell times, minimum residence times and backoff after failures. A notification should generally cause local composition on the current GPU instead of immediate route reversal. Return to integrated display ownership when the sustained workload ends and user policy permits it. Rendering contexts in running clients remain on their chosen devices unless those clients support migration themselves.

After the integrated route is stable, release unnecessary NVIDIA references and allow runtime PM to act. Do not force power-off: another application, external NVIDIA display, capture pipeline or audio function may still need the GPU.

Acceptance: automatic switching improves the intended workload without repeated oscillation, preserves session state, and restores the expected idle-power behavior when nothing else needs NVIDIA.

## 9. Proposed submission order

1. Capability report, baseline measurements and public design RFC.
2. Independently useful Smithay/niri rendering-locality fixes and diagnostics.
3. DRM contract, reference implementation, driver implementations and IGT coverage developed together.
4. Rust DRM and Smithay interface bindings aligned with the accepted contract.
5. Niri manual switching and logical-panel continuity.
6. Automatic policy, power integration and user documentation.
7. Wider hardware validation and default enablement only for capabilities actually supported.

The kernel ABI, drivers and reference compositor should be reviewed together even if they merge through different repositories. No fixed completion estimate is credible before firmware support and upstream API agreement are established.

## 10. Release criteria

The companion [test and error-handling specification](./test-and-error-handling-spec.md) is a required part of this plan. Its failure-injection cases, resource-lifetime invariants and release gates must be implemented alongside the feature. The cases are specifications, not tests already executed against a working implementation.

| Area | Evidence required |
| --- | --- |
| Correct routing | Actual owner queried and successful target presentation observed in both directions |
| Session preservation | Same compositor/client processes, correct workspace and lock state |
| Performance | Matched frame-time and latency comparisons against hybrid and static discrete baselines |
| Rendering locality | GPU identity and scanout/composition decisions traced; transfer metrics interpreted with their limits |
| Power | Integrated-route idle behavior compared with baseline, including external-display blockers |
| Robustness | Repetition, failure injection, suspend/resume, VT, lid and hotplug coverage |
| Feature interaction | VRR, scaling, color processing where supported, overlays, capture and Xwayland clients |
| Portability | Capability-based behavior on multiple supported platforms and clean refusal on unsupported ones |

A manually switched panel is an early milestone. Completion means reliable automatic dynamic display switching plus rendering and power behavior that achieves the stated benefit. NVIDIA branding or certification must not be implied by an independent upstream implementation.

## 11. Automatic switching policy proposal, 29 November 2026

This section is a researched design, not an enabled service. It supersedes the
fullscreen-only trigger in milestone F as the proposed first policy. Existing
manual commands remain available. Automatic actuation stays off until its live
admission, observation and recovery paths pass the gates below.

### Windows: what is documented

NVIDIA's published Advanced Optimus overview describes an application allowlist:
launching a listed application requests discrete display ownership; the final
listed application's exit permits a delayed integrated return. Its three modes
are Automatic Select, Optimus and NVIDIA GPU only. The overview lists automatic
promotion restrictions involving battery operation, external monitors/eGPUs and
DX9 applications, and acknowledges a brief freeze. These are the documented
product/version behaviors, not a universal specification for every laptop or
future Windows release. The public article does not expose the exact profile
contents, scoring algorithm or debounce constants.
[NVIDIA overview](https://nvidia.custhelp.com/app/answers/detail/a_id/5097).

Microsoft separately documents an optional OS-coordinated ADS path, starting
with a Windows 11 24H2 servicing update and WDDM 3.2. The page retains a prerelease
notice. It is distinct from describing all historical NVIDIA implementations.
ADS coordinates driver preparation, the mux, ownership transfer and restoration
of display state. For its seamless eDP design it specifies panel power and
brightness continuity plus PSR and suitable panel/TCon/mux capabilities. Its
initial policy does not itself switch simply because AC/DC changes.
[Microsoft ADS design](https://learn.microsoft.com/en-us/windows-hardware/drivers/display/automatic-display-switch).

Choosing a process's rendering GPU is a separate control from choosing the
panel's scanout GPU. NVIDIA documents Windows per-application GPU preferences
and says existing processes retain their selected renderer after changing a
preference. Therefore a display switch must not be advertised as migrating
arbitrary running applications' rendering contexts.
[GPU preference precedence](https://www.nvidia.com/content/Control-Panel-Help/vLatest/en-us/mergedProjects/nv3d/Setting_the_Preferred_Graphics_Processor.htm),
[existing application behavior](https://www.nvidia.com/content/Control-Panel-Help/vLatest/en-us/mergedProjects/nv3d/Manage_3D_Settings_(reference).htm).

CASO is another Windows path for improving cross-adapter presentation; its
existence is not proof that a physical mux switched.
[Microsoft CASO explanation](https://devblogs.microsoft.com/directx/optimizing-hybrid-laptop-performance-with-cross-adapter-scan-out-caso/).

### Product behavior proposed for this laptop

| Mode | Behavior |
| --- | --- |
| Auto | Prefer Intel for ordinary desktop use. Request NVIDIA for explicitly qualified performance applications on AC, and return after the final qualifying workload exits. |
| Intel | Pin panel ownership to Intel until the user chooses another mode. Independently allow explicit NVIDIA offload for applications. |
| NVIDIA | Pin panel ownership to NVIDIA until changed. Do not describe this as automatically migrating existing applications. |

The user's manual selection wins over workload inference and survives app/window
focus changes. Returning to Auto is explicit. Persist the mode; re-query actual
hardware and session state after login/resume rather than assuming the last
saved route is still valid. With Auto off, do not silently restore a saved GPU
route at boot. Initially manual remains the default; an Observe mode can show
what Auto would choose without making a switch.

Initial Auto behavior, proposed and tunable rather than copied Windows timings:

| Input or transition | Decision |
| --- | --- |
| Idle, browser, terminal, desktop effects, video playback | Keep Intel; these are not panel promotion triggers by default. |
| Qualified NVIDIA-rendered game or explicitly selected graphics profile | On AC, request NVIDIA after 2 seconds of stable demand. |
| Managed performance-app launch | Acquire the demand lease, request the route before launching when permitted, then launch with an explicit NVIDIA renderer selection; handle failure according to that app's declared fallback. |
| Alt-Tab, overview, toast or game minimization | Keep the lease and current route. Do not oscillate on focus. |
| Last qualifying application process group exits | Begin a 15-second Intel-return timer. A new lease cancels it. |
| Minimum route residence | 60 seconds from verified settlement before another automatic route change. This also applies to rapid launch/exit. |
| Plug/unplug AC while a workload is active | No immediate switch. On battery inhibit new promotions, retain the active lease, and allow the normal delayed return when it ends. |
| Manual override | Cancel policy candidates; keep an already-submitted handoff under executor control. Apply the newest desired mode only after settlement and fresh admission. |
| Recoverable failure | One attempt per demand change, at least 120 seconds backoff. Two failures within 10 minutes disable Auto until explicit reset. |
| Held/unknown route or missing quiescence proof | Stop automatic actuation immediately. Report the retained state; never blindly retry or release resources. |

These values are starting hypotheses. Tune with measured switch duration, frame
disruption, energy and real application traces. Do not claim NVIDIA uses these
numbers. Battery and power profiles do not change the existing 165 Hz / 125%
settings as a side effect; refresh/brightness policy is a separate user choice.
Do not force a mid-game mux move just because battery charge is low. Show the
power tradeoff and offer an explicit Intel override.

### Workload identity and feedback prevention

Maintain a set of demand leases, not a single foreground-app flag. Identify
processes using PID plus start time/pidfd and a verified application/executable
or launch scope. Match Steam/Proton games to their own profile/process group;
Steam, wine64-preloader or a window title alone must not classify every child
as the same game. Keep a lease while its qualifying process group remains alive,
including when the foreground focus moves elsewhere. PID reuse cannot inherit
an old lease. Unknown process identity is not an idle observation.

Each per-app rule separates two settings:

- Render preference: inherit, Intel or NVIDIA, applied by a managed launcher.
- Panel preference: automatic, demand NVIDIA or never trigger a panel switch.

Externally started applications require matching identity, a stable visible
internal-panel surface and verified NVIDIA rendering before automatic promotion.
A matched app already rendering on Intel should prompt for a relaunch through
the managed launcher rather than promising that changing the mux speeds up its
rendering. A fullscreen flag is supporting context, not proof of GPU residency.
Managed launches have explicit user-selected performance intent and may acquire
a lease before the process creates a visible surface. If promotion is blocked,
a rule can allow NVIDIA offload behind the Intel panel, or require the display
route and report that it could not launch in that requested configuration.

Explicitly exclude niri, Noctalia, Optimus Control, the policy daemon, portals,
wallpaper effects and monitoring clients from demand detection. Their own GPU
activity is not independent evidence that NVIDIA should remain the display owner.
A background compute job can keep NVIDIA powered without requiring NVIDIA panel
scanout. Conversely, moving the panel to Intel does not guarantee NVIDIA can
enter D3cold if another real client still uses it.

Total NVIDIA utilization and allocated VRAM are diagnostics, not the primary
trigger. This avoids the positive-feedback loop caused by our native NVIDIA
compositor and shell. DRM fdinfo may supply per-client engine counters where
the driver supports them; deduplicate shared clients and use timed deltas.
First validate the actual NVIDIA driver's exported fields. An unavailable field
is unknown, not zero. Do not poll NVML/nvidia-smi in a tight loop or wake a sleeping
GPU merely to decide whether it should sleep.
[Linux DRM usage statistics](https://docs.kernel.org/gpu/drm-usage-stats.html).

### Inhibitors and execution boundary

Block automatic route changes while the session is inactive/locked, lid/panel
is off, suspend/logout/shutdown is pending, topology is changing, capture or
remote desktop is active, or another handoff/recovery is outstanding. For v1,
active external displays/eGPUs also inhibit changes in either direction until
those combinations are validated. Unknown critical blocker state means no
automatic actuation. Existing stable scanout continues while blocked. Inhibitor
clearance resets candidate dwell; it does not execute an old deferred request.
Do not copy the Windows DX9 prohibition to all Proton applications; evaluate
our actual Linux presentation path and compatibility evidence.

Use one session policy owner outside the GUI. Closing Optimus Control must not
stop Auto or a handoff. Feed it niri window/topology/session events, process
lifetime events and power-supply changes. Use a bounded fallback reconciliation
poll, not a continuously animating GUI or high-rate GPU polling. Lease liveness
and renderer provenance are separate observations, each with freshness limits.
Restart dwell after stale data, a new boot, a sampling gap or topology generation.

The policy emits desired routes with reasons and demand IDs. A single serialized
executor owns manual and automatic operations through the same tested handoff
path. Add a shared single-flight lock/admission across GUI, CLI and daemon before
enabling Auto. Revalidate actual route, all inhibitors and capability at execution;
never rely on the last GUI label. There is no new firmware or sysfs actuator in
the policy service. A manual request supersedes an unsubmitted automatic one.
A submitted operation must finish or recover according to the coordinator; policy
must not cancel it by killing a helper or timing out a UI request.

After settlement, verify output mode/scale, native composition and Noctalia's
renderer/readiness. Request shell migration only when needed, retain the pidfd
exit watcher, verify the replacement is alive and using the target renderer,
and apply the panel-aware widget launcher. A queued restart is not readiness.
Do not report success from process exit code alone. Software readiness still
must not be renamed physical visible-frame verification. A failed shell migration
or unresolved display state blocks subsequent automatic decisions.

State flow: observe -> qualify -> request -> settling -> verify desktop -> stable.
An inhibited candidate returns to observe. A recoverable failure enters backoff;
held or uncertain results enter an explicit error state. Only the executor
performs a switch. The UI should show Auto/Intel/NVIDIA, current versus desired
route, the application holding NVIDIA, return countdown, inhibitor reasons,
activity history and a pause/override control. No fabricated utilization or
progress percentages.

### Reuse and remaining prerequisites

The standalone experiments/display-handoff policy already implements monotonic
dwell, residence, sample-gap invalidation, generation checks and failure backoff.
Its tests use supplied observations; it is not a live application detector or
a service wired into the installed manual coordinator. Reuse the tested state
logic where its contract fits, and extend it for demand leases/manual overrides.
Do not start another competing timer/state machine in the GPUI view.

Before allowing Auto to actuate on this laptop:

1. Validate repeated manual cycles, post-switch login/logout and teardown, not
   just the one successful UI transaction. Keep the existing fresh-NVIDIA
   reverse-bootstrap limitation as a hard capability gate.
2. Add and test process-group/pidfd leases, renderer evidence, power/session/
   capture/topology inhibitors and the shared executor admission.
3. Run Observe mode against real workload timelines: games, launchers, browser
   video, compute, Alt-Tab, overlapping games, notifications and app crashes.
   It must neither promote for the shell nor release a still-live game lease.
4. Exercise missing telemetry, process reuse, suspend/resume, daemon restart,
   rapid power changes, external-display arrival, stale candidates and simultaneous
   manual/automatic requests. No sampling gap may count toward dwell.
5. Require successful target presentation and desktop readiness on both routes,
   preserved 165 Hz and 125% scale, live plugins/input, and a recoverable failure
   outcome. Explicitly test slow shell exit beyond five seconds.
6. Compare matched native/manual/automatic game frame pacing, switch duration,
   GPU/CPU copies and idle energy. Panel return and GPU power-off are distinct
   acceptance checks. Verify that telemetry itself does not prevent runtime PM.

The policy can be implemented and observed while these prerequisites are being
closed. It must remain labeled Observe or unavailable when the hardware/runtime
evidence does not yet permit automatic actuation. No automatic route changes
were enabled by this design work.
