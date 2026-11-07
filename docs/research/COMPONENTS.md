# Installable Optimus components

The policy decision engine is independent of a compositor. Compositor adapters
provide observations and execute presentation-safe handoffs. Hardware providers
implement the supported panel/firmware sequence. An unsupported backend or
hardware provider must report unavailable capabilities, rather than imitate
support using a process restart or a different physical route.

## Component boundaries

| Component | Responsibility | Distribution boundary |
| --- | --- | --- |
| Policy core | Qualification, demand leases, residence, battery rules, override and backoff | Shared package; no niri/KWin/Mutter calls |
| Session service | Normalized observations, persisted configuration, authenticated IPC, single-operation coordination and recovery journal | Shared userspace package |
| Compositor adapter | App/window identity, capture and session state, renderer adoption, presentation readiness, color/scaling preservation | Separate niri, KWin and Mutter integrations |
| Kernel/driver provider | Endpoint reservations, firmware MUX phases, scanout verification, resource lifetime and guarded rollback | Kernel and NVIDIA ABI matched packages |
| Platform provider | Board/panel pairing, ACPI/firmware constraints and supported physical topology | Explicit hardware support manifest |
| Optimus Control | Manual/Auto selector, application profiles, capability display and activity | Optional shared native GUI and CLI |
| Shell/login integration | Shell renderer refresh and greeter route where required | Optional Noctalia/SDDM adapters |

Noctalia is not a policy dependency. Its current restart/readiness check needs to
become an optional shell participant; supported sessions must have a compositor
readiness path when that shell is absent. Other shell adapters can participate
without changing the policy engine. The current implementation still contains
Noctalia-specific checks and must not be advertised as shell independent yet.

## Common adapter contract

An adapter must publish a versioned, generation-stamped snapshot containing:

- Session and compositor identity and actual supported capabilities.
- Physical panel route, native composition device, mode, scale and readiness.
- Stable application identities with PID/start-time provenance. X11 proxy PIDs
  need actual client resolution; a proxy's GPU use cannot qualify another app.
- Workload evidence and its availability, capture/lock/suspend/topology blockers.

The shared controller proposes a target with its reason and observed generation.
The session adapter revalidates that generation and all admission conditions,
serializes with manual requests, then performs the handoff. Its result contains
the verified physical route, unchanged session identity, retained mode/scale and
presentation/participant readiness, or a specific recovery/failure state.
Unknown telemetry and uncertain firmware execution remain explicit. A request
acknowledgement is not physical-image proof. Existing decoder/application GPU
devices are not migrated by a panel ownership change.

Use the existing authenticated per-user IPC initially, with a versioned shared
schema. GUI and policy must not depend on compositor-specific command names.
KWin and Mutter adapters are planned work, not supported implementations.

## Installation and update model

1. Detect actual compositor/build, kernel/driver ABI and physical MUX capability.
2. Select an exact supported adapter/provider manifest. A desktop with an NVIDIA
   GPU alone does not establish support for an internal-panel MUX handoff.
3. Install tested prebuilt userspace, compositor and driver packages together.
   Only supported combinations should expose Auto capability.
4. Keep source patches in each compositor's package build recipe. CI applies
   them to a pinned source version, builds packages and runs contract checks.
   An update hook checks compatibility and enables the matching adapter. It
   must not blindly edit an installed binary or apply an old patch to new source.
5. Ship prebuilt kernel modules for supported distro kernels. DKMS can provide
   an automatic local rebuild fallback; users should not compile by hand.
   NVIDIA DRM/NVKMS changes still require matching driver interfaces and runtime
   libraries. Splitting source components does not remove those ABI dependencies.
6. Retain the previous working package set, record its manifest and disable Auto
   on incompatible or incomplete upgrades. A failed compatibility check must not
   trigger a physical switch merely to test whether the update works.

## Upstream updates without blocking the package transaction

Keep stock compositor packages installed and keep Optimus builds in a private,
versioned prefix. Do not replace the distro's executable or rewrite its package
database. A source patch set belongs to a supported upstream revision and is
built into an optional Optimus session package. GNOME needs a compatible Shell
and Mutter combination, not an arbitrary replacement libmutter.

An Arch post-transaction hook should enqueue a short background job after a
compositor, kernel or NVIDIA update. It must not recursively invoke pacman while
the package database is locked. It must not wait for a source build in the
package transaction. The worker snapshots exact installed versions, selects an
applicable patch manifest, builds in an isolated environment, and validates the
result before publishing a complete component set.

Build identity includes architecture, compositor source revision and patch-set
digest, kernel release/ABI, NVIDIA driver ABI/runtime and required library ABI.
Reuse a matching CI-built package when available; local automatic source builds
are the fallback. Unknown source revisions are unsupported until a patch passes
its source and integration gates. A failed patch application needs maintenance,
not a forced fuzzy patch or a held-up upstream upgrade.

Publish by atomically selecting a verified versioned release. Never unload an
active display driver or restart a logged-in compositor from an update hook.
Kernel/driver changes become pending for a suitable next boot; compositor
changes become pending for a suitable next login. Retain the active component
set and previous boot/session option while staging the candidate. Kernel module
and matching userspace libraries must be updated as a coherent component set.

If rebuilding fails, the upstream package transaction still completes. The stock
session remains available. Optimus Auto reports the incompatible version and
stays unavailable for that combination until a matching component set exists.
This preserves normal upstream updates; it cannot promise uninterrupted Optimus
functionality across every incompatible upstream change.

## Current implementation and migration

The pure `policy/engine.py` already provides the first boundary. `policy/service.py`
still combines shared coordination with niri session observations;
`policy/executor.py` still calls niri and checks Noctalia. The GPUI client speaks
the session service's IPC but the installer/session launcher remains niri aware.

Move the existing, working niri observation/actuation paths into a niri adapter
behind the shared contract, preserving their actual hardware tests. Extract
optional shell readiness from the executor. Build and validate one complete
packaged niri/platform bundle first. Then implement KWin and Mutter adapters
against the same contract and validate them in their real sessions. No empty
adapter or mocked contract suite should be listed as compositor support.

The current prototype is an Acer PHN16-71 and patched-niri installation. It is
not yet a universal installable product. Packaging and additional compositor
implementations remain work separate from the active automatic-switching test.
