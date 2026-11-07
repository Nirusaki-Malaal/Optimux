# Local niri prerequisite series

Patch 18 retains gamma-control state on the logical output across physical
handoff, keeps the client's advertised ramp size stable and resamples to the
target CRTC's LUT size. Color requests during a frozen handoff are retained
for replay after commit. Gamma failure is logged without reclassifying a
successful physical handoff as held. Hardware automatic restoration remains
unverified until this compositor candidate is started and switched.

Patch 17 prepares current client textures before raw-GLES screenshot UI,
screen/window screenshots, portal captures, screen transitions and unmap
snapshots. Ordinary output preparation now visits windows on that output
rather than every monitor. The real two-GPU popup-sized capture test checks
ARGB/ABGR, linear/tiled producers, transparency and repeated partial damage
without CPU transfer fallback. This is component evidence; the reported live
Nautilus-menu artifact and screenshot failure still need operator validation.

Base: `541d1389cda14ca9d97c76b16ce2dd5e241b0ce8`.

These are local review patches. They have not been submitted, accepted or merged upstream. They do not implement physical display switching or Advanced Optimus.

Apply in order using `git apply` in a clean checkout of the base:

1. `0001-rendering-topology-diagnostics.patch`: cached composition/scanout-node diagnostics through IPC and CLI, without initializing a renderer or inferring handoff support.
2. `0002-renderer-context-and-snapshot-safety.patch`: bounded context-isolated UI caches, MRU title/scope caches, context/scale/privacy-aware resize snapshots, incompatible-source fallback, software EGL tests and explicit opt-in Intel/NVIDIA render-node tests.
3. `0003-experimental-coordinator-and-ci.patch`: standalone coordination/inventory experiment, fault traces and negative controls, nested IPC smoke helper, CI for the experiment and software EGL regressions.
4. `0004-renderer-resources-on-all-gpus.patch`: initialize compositor resources/programs on every registered renderer, make repeated initialization idempotent, and reload custom shaders on all renderers. Pixel tests cover per-context programs, replacement, invalid compilation and removal, with software and explicit hardware test entry points.

5. `0005-portable-compositor-captures.patch`: immutable closing/screen captures with negotiated DMA backing, explicit polled PBO preparation when needed, context-local destination copies, privacy and real-GPU migration tests.

6. `0006-output-local-composition.patch` selects the output GPU for TTY composition and surface feedback. DMA-BUF validation leaves unhinted buffers available for the output renderer to import first.

7. `0007-output-local-image-copy-capture.patch` uses the output renderer for Wayland image-copy sessions and refreshes buffer constraints on a renderer change. An explicit render-node test verifies capture pixels on both GPUs.

8. `0008-separate-logical-output-from-kms-route.patch` gives TTY outputs a backend-owned physical route and lets pending redraw and capture tolerate an absent binding.

9. `0009-workload-policy-for-handoff-coordinator.patch` adds opt-in route policy to the standalone coordinator, including fresh workload evidence, dwell, minimum residence and failure backoff.

`complete-local-series.patch` contains the same combined tree change. Run `python verify_series.py --source-only` to exclude the separate current wiki edits or use the default to check an otherwise clean source tree. The verifier checks sequential application and equivalence using a temporary Git index. This does not alter the checkout or its real index. Patch application has been verified; individual patches have not each been separately compiled in clean worktrees.

## Review constraints

The context-cache fixes prevent incompatible GL resource reuse. Raw captured textures are not portable backing. Snapshot rejection uses the existing non-animation window rendering fallback; it does not transfer texture contents to the destination GPU. Screenshot UI and resize snapshot backing, screencasts, DMA-BUF feedback, output identity and source-buffer synchronization still need work before selecting a different composition renderer.

The hardware test opens render nodes, rejects software fallback and checks actual pixels on both GPUs. It does not own a KMS primary node, actuate the MUX, or establish kernel/firmware recovery safety.

The standalone coordinator emits abstract commands only. No automatic policy or actuator is connected to the active compositor.

## Executed checks and future tests

See `../validation/runtime-results.json` and the adjacent logs for exact executed checks. The system-level matrix in `../test-cases.csv` remains distinct from userspace unit tests. None of its physical handoff cases may be marked passed based on this patch bundle.

The proposed paired-driver contract, unresolved sequencing and acceptance requirements are in `../driver-handoff-contract-rfc.md`.

Capture transfer is explicit: a future handoff coordinator must prepare source captures, resolve destination imports, and handle topology/new-capture generations before changing renderers. The helper does not implement that policy or physical switching. Hardware tests cover a 32x24 capture in both directions, with Intel DMA and a one-time NVIDIA PBO fallback; they do not measure whole-frame offload elimination. See ../validation/runtime-results.json for exact logs. The verifier now checks equivalence to the current source tree as well as the complete patch.

Patch13 adds the native client-buffer migration probe, the pinned local Smithay
compatibility dependency and MultiRenderer manual snapshots. Its dependency
patch and reproduction limits are documented in ../patches-smithay/README.md.
