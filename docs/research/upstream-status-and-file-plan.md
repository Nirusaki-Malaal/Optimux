# Upstream availability and file-level implementation plan

Updated 15 November 2026. This document separates existing upstream code, proposed work, and the local prototype. Nothing here has been submitted or merged upstream.

## Inspected baselines

- niri main: `541d1389cda14ca9d97c76b16ce2dd5e241b0ce8`, plus v26.04 for comparison.
- NVIDIA open kernel modules: tag `620.70.06`, matching the running driver.
- Linux DRM documentation and a sample of current connector/UAPI source. This was not a build or complete audit of the current Linux tree.
- Local branch in the niri checkout: `feat/dynamic-display-handoff`.

## Availability matrix

| Required part | Upstream status in inspected stack | Reuse or missing work |
| --- | --- | --- |
| Atomic KMS, connectors, planes and presentation events | Available | Use normal DRM infrastructure; it does not create a transaction spanning two DRM devices |
| DMA-BUF exchange and format/modifier negotiation | Available | Niri already builds feedback and imports buffers; cross-device allocation and fallback constraints remain |
| DRM synchronization infrastructure | Available in Linux | Audit each end-to-end path; no `syncobj` integration was found in the inspected niri source, so protocol wiring must not be assumed complete |
| NVIDIA display MUX PRE/SWITCH/POST and state controls | Present internally | Reuse NVIDIA code through an agreed driver interface; private NVKMS controls are not a generic niri backend |
| NVIDIA platform discovery | Partial | Internal mapping includes a hard-coded ACPI/display pair; general hardware support needs validation and discovery work |
| Generic coordinated dynamic display-handoff contract usable by this compositor | Not available in the inspected stack | Agree on topology, authority, ordering, quiescence, events and recovery before shipping an actuator |
| Intel/NVIDIA retained-frame handoff | Not established here | Requires paired driver implementation and panel validation; functional blanking and retained-frame transitions need distinct capability reporting |
| Niri multi-GPU output handling | Available | Extend existing TTY/udev/device handling rather than building a second display server |
| Niri direct-scanout machinery | Available, constrained | Verify secondary-GPU buffers and format/modifier restrictions with valid composition fallback |
| Niri per-output composition GPU selection | Missing for this design | Startup primary renderer remains central; audit cached textures and capture paths before changing renderer selection |
| Niri logical-panel continuity through connector ownership change | Missing for dynamic MUX handoff | Preserve output identity, workspaces, focus, lock state, scale and preferences |
| Automatic switching policy and recovery controller | Missing upstream for this feature | Local first-slice coordinator now implemented; no actuator or automatic policy is connected |
| Kernel/firmware fault tests for the new interface | Missing because interface/driver work is not implemented | KUnit, IGT and physical hardware tests remain required |

Sources: [NVIDIA release-matched known issues](https://download.nvidia.com/XFree86/Linux-x86_64/620.70.06/README/wayland-issues.html), [NVIDIA MUX implementation](https://github.com/NVIDIA/open-gpu-kernel-modules/blob/620.70.06/src/nvidia-modeset/src/nvkms-rm.c), [NVKMS interface](https://github.com/NVIDIA/open-gpu-kernel-modules/blob/620.70.06/src/nvidia-modeset/interface/nvkms-api.h), [niri backend at inspected commit](https://github.com/niri-wm/niri/blob/541d1389cda14ca9d97c76b16ce2dd5e241b0ce8/src/backend/tty.rs), [DRM KMS documentation](https://docs.kernel.org/gpu/drm-kms.html).

## Implemented first slice

The code lives under `niri-upstream/experiments/display-handoff`. It is a separate, dependency-free Rust package inside the niri checkout, deliberately not linked into the compositor. That allows executable tests now without inventing a kernel ABI or changing the active display pipeline. It is an engineering prototype for review, not upstream acceptance or an operational Advanced Optimus implementation.

| File | Implemented responsibility |
| --- | --- |
| `experiments/display-handoff/Cargo.toml`, `Cargo.lock` | Standalone package, no third-party runtime or test dependencies, unsafe code forbidden |
| `experiments/display-handoff/src/coordinator.rs` | Validated requests; per-transaction and per-operation IDs; event ordering; monotonic timers; quiescence requirement; one-attempt rollback; blocked-state rearm |
| `experiments/display-handoff/src/inventory.rs` | Bounded read-only sysfs inventory, PCI/driver identity, unknown/partial observations and explicit warnings |
| `experiments/display-handoff/src/main.rs` | Read-only CLI; explicitly reports backend not implemented and hardware capability undetermined |
| `experiments/display-handoff/src/lib.rs` | Public prototype boundary, with no ioctl or firmware implementation |
| `experiments/display-handoff/tests/coordinator.rs` | Deterministic failure/event traces, timeout and rollback tests, 1,000 simulated bidirectional round trips and 512 seeded fault traces |
| `experiments/display-handoff/src/coordinator/tests.rs` | White-box exhaustion tests for transaction and operation identifiers |
| `experiments/display-handoff/tests/inventory.rs` | Filesystem/CLI integration tests for renumbering, disappearance, broken links, malformed/oversized attributes and refusal to infer MUX capability |
| `experiments/display-handoff/tools/check_mutations.py` | Two targeted negative controls, built only in generated copies, to verify regression tests catch broken coordination |
| `experiments/display-handoff/README.md` | Build instructions, invariants, integration limitations |
| `.github/workflows/ci.yml` | Separate formatting, Clippy, debug and release test job for the experiment |

The coordinator emits abstract commands to a future backend. Test doubles supply completion and quiescence evidence. Only a real driver/backend can establish those guarantees; the prototype does not acquire real PM references, pin scanout buffers, enforce kernel access or recover firmware.

## Next local niri changes, after review of the first slice

Runtime work has started: `src/render_helpers/context_cache.rs` now provides bounded
per-context caching, used by the hotkey overlay, configuration notification and MRU title/scope panels.
Resize snapshot caches now isolate renderer contexts, scales and privacy variants;
incompatible source textures use fallback rather than partial cached rendering.
This does not provide portable captured content.
`RenderingInfo` IPC, CLI and backend plumbing report cached composition/scanout
topology with dynamic handoff explicitly reported as unimplemented. These changes
do not enable renderer selection or physical switching.

The following describes the remaining work, including partial integration points:

1. `src/backend/display_handoff/mod.rs` and `policy.rs`: move/adapt the reviewed coordinator into the compositor and add policy only after a backend exists. Keep transition commands asynchronous. Bind events to both transaction and operation tokens. Add event-loop timers, session invalidation and structured diagnostics.
2. `src/backend/tty.rs`: attach a controller to each verified logical panel, hold backend resources during pending work, connect actual KMS completions, and reconcile topology on udev/session events. Use a driver-verified panel-route identity, not matching eDP names or guessing from EDID alone. Do not mark sysfs inventory as capability proof.
3. `src/backend/mod.rs`, `src/niri.rs` and layout/output integration: preserve one logical output while the physical route changes. Keep lockscreens and clients intact through a zero-active-route interval. The exact extraction boundary requires a full output-lifetime audit.
4. `src/backend/tty.rs`, `src/render_helpers/renderer.rs`, `resources.rs`, `shaders.rs` and affected caches: implement output-local composition, renderer-specific resource initialization and valid fallback imports. Do not simply replace `primary_render_node` globally.
5. `src/handlers/mod.rs`, `src/niri.rs` and `surface_dmabuf_feedback()` in the TTY backend: align import validation, per-surface feedback and buffer releases with the selected rendering/scanout paths. Preserve protocol lifetime guarantees; independently audit explicit-sync integration.
6. `src/handlers/image_copy_capture.rs`, `src/screencasting/mod.rs`, `src/screencasting/pw_utils.rs` and affected capture code: preserve capture correctness through renderer/output changes. Select supported transfers explicitly; no premature buffer release.
7. `niri-config/src/lib.rs` plus a proposed `niri-config/src/display_handoff.rs`: explicit opt-in policy, capability gating, dwell and backoff. No debug toggle that bypasses unsupported firmware checks.
8. `niri-ipc/src/lib.rs`, `src/cli.rs`, `src/ipc/server.rs`, `src/ipc/client.rs`: composition/scanout diagnostic query implemented; actual route transitions, pending phases, blocked reasons and actuator controls remain absent. Wire-format and headless backend query tests have been added.

Per-output rendering can be developed on static multi-GPU outputs independently of dynamic switching. It still needs real renderer integration tests; the current coordinator tests do not validate rendering locality.

## Kernel and NVIDIA work, with proposed files

These are RFC-level placements, not accepted kernel API names or patches already made:

| Component | Proposed files or existing files to extend | Implementation intent |
| --- | --- | --- |
| DRM coordinator | New `include/drm/drm_display_mux.h`, `drivers/gpu/drm/drm_display_mux.c`; related Kconfig/Makefile and any agreed UAPI changes | Shared physical-panel/route identity, transaction ownership, coordination callbacks, completion and recovery contract |
| DRM tests | New KUnit tests alongside DRM tests, plus new IGT test after UAPI agreement | Invalid relationships, TEST_ONLY, races, lifetime accounting, phase fault injection and access control |
| Intel display driver | Existing atomic enable/disable and panel/PSR paths; a new mux helper only at a maintainer-approved location | Source/target preparation, AUX and link ownership, retained-frame support where possible, suspend/teardown serialization |
| NVIDIA display core | Existing `src/nvidia-modeset/src/nvkms-rm.c` and `src/nvidia-modeset/interface/nvkms-api.h` | Reuse verified PRE/SWITCH/POST controls, generalize validated discovery, propagate failures without guessing flag or panel values |
| NVIDIA DRM bridge | Existing `kernel-open/nvidia-drm/nvidia-drm-connector.c`, `nvidia-drm-drv.c` and associated modeset/KAPI code | Expose agreed capabilities; integrate ordering, PM, lifetime, quiescence and event semantics with the NVIDIA display stack |
| Rust DRM/Smithay | Binding changes plus DRM backend, multi-GPU renderer and DMA-BUF modules in the pinned dependencies | Typed capability/event access and resource-safe asynchronous dispatch; no private RM calls in compositor policy |

A kernel-facing implementation requires the full relevant source trees, a reviewed transaction model, matched NVIDIA headers/firmware and a dedicated test kernel. A full NVIDIA tree was subsequently found at `/usr/src/nvidia-620.70.06`, and the running kernel is now `7.3.4-arch1-2`, matching installed headers. The downloaded research files remain a source sample. The live kernel is now 7.3.4-arch1-2, matching installed headers; the earlier mismatch is resolved. No speculative ioctl numbers, private out-of-tree module, or guessed ACPI writes have been added.

## Dependency order and stop conditions

1. Validate this coordinator and inventory code, then review interfaces and gaps.
2. Audit and implement niri rendering locality on fixed multi-GPU outputs.
3. Develop the DRM RFC, reference backend and paired driver support together, with kernel tests.
4. Integrate the reviewed controller into niri and validate explicit switching.
5. Add automatic policy and power behavior only after manual recovery and lifetime tests pass.

Missing capability, unbounded/non-recoverable firmware calls, or failure to establish quiescence blocks hardware actuation. This does not block independent userspace and rendering work. No userspace coordinator can guarantee absence of kernel panics in an unimplemented or defective driver path.

For full test requirements see [test-and-error-handling-spec.md](./test-and-error-handling-spec.md); local implementation results are tracked separately from those 44 system-level cases.

Executed first-slice checks and raw evidence are recorded in the original workspace validation records.

The local review series and its application verification are in [niri patch series](../../history/compositors/niri/README.md). The source-linked [driver contract draft](./driver-handoff-contract-rfc.md) identifies the actual NVIDIA entry points and unresolved paired-driver requirements.

A subsequent driver slice is now implemented in an isolated NVIDIA source copy: read-only initialized-MUX/route KAPI query, a nonfatal DRM encoder diagnostic, ABI mismatch protection and a display-ID shift fix. Five modules build against the current kernel; no patched module is installed or loaded. See [NVIDIA patch series](../../components/drivers/nvidia/patches/README.md). Offline [ACPI findings](./platform-acpi-findings.md) identify a panel-ID mismatch and an EDID selection gap that must be addressed before physical handoff work.
