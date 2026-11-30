# Active implementation progress

## Latest checkpoint: NVIDIA measurements and Night Light candidate

The user switched to NVIDIA on boot 362d9618 without restarting niri PID 1509.
IPC reports idle NVIDIA route, transaction 1 / operation 9, native NVIDIA
composition and default rendering. Current Intel release overview baseline
is 153 to 156 completion FPS. The first NVIDIA run was 112 to 144 FPS;
subsequent sustained runs were 50 to 52 and 58 to 67 FPS. Do not present the
initial run as stable performance. All these NVIDIA windows report zero CPU
transfer attempts. Latest render-submit p95 is about 4 ms and completion p95
about 24 ms. NVIDIA boosts through P0/P5, reaching 1110 MHz in the clock trace;
it is not permanently stuck in P8. No clock limits were changed. Stable
165 FPS is not achieved. These are callback timings, not GPU timer queries.

Evidence: validation/overview-workload-1795357266622760049.json,
validation/overview-workload-1795357430681386242.json,
validation/overview-workload-1795357525316284683.json and
validation/nvidia-sustained-animation-clocks.csv.

Night Light had no logical-output gamma replay on handoff. Read-only modetest
shows Intel GAMMA_LUT_SIZE 262145 versus NVIDIA 1024, with no active NVIDIA
gamma blob. Patch 18 adds retained logical gamma state, stable advertised size,
channel-preserving interpolation, deferred updates while frozen, and target
replay after a committed/recovered route. Output removal clears retained state.
Color failure alone does not falsely hold a successful physical transaction.
271 ordinary tests passed; 18-patch tree 48634ed23381eb683fb8f12c303541f0aa8cd76f
verified. The release candidate is installed with rollback, but the current
compositor remains the earlier binary. Automatic Night Light restoration on
physical handoff is not yet verified. Noctalia force toggles did not establish
a live gamma restoration; its final enabled/force settings and 4200K night
temperature were restored unchanged. Evidence: validation/logical-gamma-tests.log,
validation/logical-gamma-install.log, boot-test/manual-stack/logical-gamma-installation.json
and validation/nightlight-*-properties.log. Continue performance/frame-pacing
investigation, then Nautilus menu artifacts; Intel return remains unfixed.

## Current runtime: new boot verified without switching

On boot 362d9618-3c00-40f8-a5a7-1e3c9504da29, the user requested readiness
testing without a GPU switch. Kernel build #4 and the optimized compositor
are loaded; all seven required graphics/coordinator module identities match.
The loaded Predator Sense module also matches its staged build ID, exposes
13 controls, reports balanced-performance and has no daemon status errors.
The real two-GPU raw popup-sized capture test passed again on this boot.
Intel remains the active scanout device. Manual state is unbound with
transaction and operation zero and no error. No MUX switch was triggered.
Evidence is in validation/post-reboot-readiness.json. NVIDIA animation FPS,
live menu quality, reverse switching and recovery remain unverified on this
candidate. The passive CRTC sequence measurement is not rendered FPS.

## Latest checkpoint: performance priority, optimized compositor installed

The user postponed reboot and prioritized performance before Nautilus menu
artifact work. The installed compositor had come from the unoptimized Cargo
debug profile, with only debug symbols stripped. Built and installed the actual
release profile (opt-level 3, thin LTO) on 22 November 2026. The initial runtime
preparation script now selects the release cache, and the new versioned installer
builds release explicitly and preserves compositor/manifest rollback copies.

The same candidate includes patch 17: prepare cross-GPU client textures before
screenshot UI, direct screen/window capture, portal capture, transitions and
unmap snapshots. Per-frame preparation is scoped to the output's windows. The
17-patch series reproduces tree 0f5828f4b0e03fe270461d4c269cc1c392a457da.
Validation: 270 ordinary tests passed, 11 hardware/explicit tests ignored; the
separate real Intel/NVIDIA raw capture test passed ARGB/ABGR, linear/X-tiled,
transparent pixels and eight partial updates per combination, without CPU
transfer fallback. User config validation also passed as nirusaki.

The running compositor is still the old debug executable. The overview benchmark
now checks the live socket peer's executable hash before changing the view and
correctly rejects this mismatched session. A user-controlled logout/login or
planned reboot loads the optimized candidate. No 165 FPS result is claimed
before that hardware measurement. Predator Sense remains reboot-pending. The
user says Nautilus was opened after the NVIDIA switch; its reported context-menu
artifact remains unconfirmed and is next after performance. Intel return and
failure recovery remain incomplete.

Evidence: boot-test/manual-stack/optimized-compositor-installation.json,
validation/capture-optimized-build.log, validation/capture-preimport-tests.log,
validation/raw-popup-native-test.log, validation/capture-preimport-series.log,
validation/optimized-benchmark-reload-gate.log. Rollback is under
boot-test/manual-stack/revisions/optimized-capture.

## Current checkpoint: Predator Sense support staged and installed, reboot pending

The user's current priority is Predator Sense restoration, followed by NVIDIA
screenshot/menu corruption and performance, then Intel return. On 22 November
2026 the running 7.3.4-optimus-manual kernel lacked CONFIG_RUST, and the
predatrix_sense module was absent. The daemon ran with no supported controls.
This is recorded in validation/predator-before-restore.json.

Installed the matching Rust standard-library sources, exposed the existing
Predator Sense bindgen binary, enabled CONFIG_RUST and completed the full kernel
build. Predator Sense 0.6.1 needed a split source/build header lookup adaptation;
its real C/Rust ABI check passed for 17 structures and 51 accessed fields.
The driver and experimental NVIDIA/coordinator modules built successfully.
The verified complete module tree, kernel and initramfs are now installed in
the existing manual boot entry. Boot defaults and the running compositor were
not changed. A cross-filesystem backup rename failure was corrected by keeping
the module rollback tree on the system filesystem; original hashes were
verified intact before retrying installation.

Evidence: boot-test/manual-stack/predator-support-installation.json and
validation/predator-installed-verification.json. Rollback records live under
boot-test/manual-stack/predator-rust/rollback. Reboot into the same manual
entry is required. Predator runtime controls and performance improvement are
not yet verified. No NVIDIA screenshot/menu fix or Intel-return fix is claimed.
After reboot, check the loaded driver identity, predatorctl status and daemon
errors before measuring the same overview workload again. Prior zero-CPU-copy
timings remain evidence of lag; missing thermal/power control is a performance
factor to test, not a proven complete explanation.

Patch 8 separates logical outputs from KMS bindings. TTY redraw and
image-copy capture tolerate a route gap while keeping the output alive.
A managed detach and reattach still needs kernel transaction events.

Patch 7 adds output-local Wayland image-copy capture and renderer-change
constraint updates. The ordinary suite and two physical render-node tests
passed. Live client renegotiation remains unverified.

Patch 6 implements output-local TTY composition and surface feedback. The
264 ordinary tests and the explicit Intel/NVIDIA render-node import test
passed. See `validation/output-local-results.json` for scope and source hashes.
Physical switching, KMS presentation and measured transfer savings remain
untested.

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

## Earlier rfc3 suspend admission checkpoint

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

## Earlier 67-case endpoint publication checkpoint

Implemented a local DRM registry under the existing experimental authority
option, real i915/NVIDIA publication adapters and registered paired resource
acquisition. Lookups retain callback modules and DRM allocations. Withdrawal
removes discovery without waiting across PM; callbacks admitted earlier must
use independent driver lifetime protection and unwind if withdrawal occurred.
Old handles stay offline after re-publication. i915 retires/withdraws before
draining. NVIDIA withdraws before private teardown; all-device removal now
uses DRM unplug like single-device removal.

All 67 checkpoint cases pass with KASAN/lockdep and no diagnostic markers.
All 67 pass on four vCPUs with strict KCSAN; one clocksource report keeps its
diagnostic gate failed. Eight new cases cover actual publication adapters,
registered pair cleanup, missing peers, stale handles, withdrawal during own
and peer PM acquisition, duplicate/module ownership checks, and a kernel
thread retaining a successful lookup across withdrawal.

Built a real custom vmlinux and its export table. i915 links with W=1 and
KCFLAGS=-Werror. The enabled NVIDIA publication branch compiles with the real
same-build vmlinux export table after clean conftest regeneration. A missing-
symbol-table bypass attempt had failed a removed timer API, so no successful
build uses that bypass. A stale old coordinator .ko was caught by binary
inspection: modules_prepare had not generated scripts/module.lds. After proper
preparation, the fresh coordinator module links and has the expected 7.3.4
vermagic and registry imports. Initial incomplete build attempts are preserved.
No code was installed, loaded or switched.

Linux registry patch 3 and i915 publication patch 4 are local RFCs. Original
patches 1/2 are unchanged. Ten NVIDIA patches reproduce all 43 changed files.
The newly tracked private-header preimage matches the official pinned tag.
Real peer grouping, request/group lifecycle binding, reset/suspend/session
integration and actual hardware operation callbacks remain. The registry is
not switching capability evidence. See registry/README.md and
validation/endpoint-registry-results.json for precise scope.


## Intel endpoint reservation continuation

Implemented i915_handoff.c/.h and a five-file Linux 7.3.4 RFC. The embedded
gate retires/drains before i915 unregister disables PM/display resources.
Endpoint acquisition resumes outside admission locks, rechecks DRM authority
and lifecycle generation, then retains a tracked Intel wakeref and FB/private
lifetime. System-PM prepare refuses live borrowers and closes admission;
complete reopens non-retired gates. Final borrower release follows FB/PM
cleanup. Saturation fails closed.

All 59 cases pass under KASAN/lockdep with no diagnostics. All 59 also pass
on four vCPUs with strict KCSAN, but six PS/2/clocksource reports leave its
whole-kernel gate failed. The current code links into the full i915.o against
real private headers with W=1 and KCFLAGS=-Werror. The patch round-trips all
five files and matches the project/source copies. Checkpatch has no errors
or checks, with one new-file MAINTAINERS warning; existing i915 path coverage
already includes those files.

KUnit uses actual helper bodies and real DRM/files/FB/PM primitives, but minimal
private layouts and tracked-wakeref/NVKMS doubles. A test destroys the real
test framebuffer on the final of two borrow releases before the retirement
thread can complete. Mixed Intel/NVIDIA reservation acquisition/unwind passes
in both endpoint orders. This is not real i915 unbind, system suspend, reset
or physical handoff validation, and is not an upstream-bug reproduction.
Nothing was installed, loaded or switched. Provider lookup/registration,
reset/session invalidation, firmware pairing and the Intel/NVIDIA physical
sequence remain. Exact evidence: validation/i915-endpoint-results.json.


Current consolidated audit and ordered remaining work: [CURRENT_STATE.md](CURRENT_STATE.md).
Previous chat context is imported, and the implementation goal is active in the current chat.

Latest continuation, 16 November 2026: the interrupted endpoint run completed
38/38 kernel tests. The next paired resource-acquisition implementation now
passes 47/47 under UML/KASAN/lockdep with no diagnostic markers. It acquires
driver resources outside ownership locks, pins both callback modules, rechecks
both authorities after sleeping acquisitions and unwinds in reverse order.
Independent owner lifetime and epoch-only peer revocation are tested. W=1
module build passes. Endpoint changes are packaged as NVIDIA patch 9; all nine
patches reproduce all 42 source files exactly. All 47 cases also pass on four vCPUs with strict KCSAN, but its overall gate
exits 3 for a capable/kthread_is_per_cpu task-flags report during DRM fixture
creation. Raw diagnostics are preserved; this is not a clean KCSAN result.
See `kernel-handoff/paired-resource-pins.md` and the final manifests under
`validation/dmux-paired-pins-final-*`.

The old disposable /tmp source/build tree was lost. Verified Linux source is
restored under `kernel-handoff/build-cache/linux-7.3.4`; source-path.txt now
points there. /mnt/files symlink creation returned ENOSPC despite free-space
reporting, so current disposable kernel builds use /tmp. Full NVIDIA make hit
that symlink error after reporting both OS-agnostic objects up to date; direct
kernel-open kbuild using existing links passed. No module was installed or
loaded. The next driver task is Intel lifecycle admission before unregister
disables PM/display state, then its endpoint reservation callback. Physical
handoff, firmware pairing and retained-frame sequencing remain unimplemented.

Objective remains active: automatic dynamic display switching in Wayland/niri with
session continuity, correct resource lifetime and measured rendering locality.
Advanced Optimus has not been achieved. No physical panel switching has been attempted.

## Current checkout

`/mnt/files/optimus-research/niri-upstream`, branch `feat/dynamic-display-handoff`,
based on `541d1389cda14ca9d97c76b16ce2dd5e241b0ce8`. Changes remain local and uncommitted.
The user's active compositor has not been replaced.

## Implemented and exercised

- The 43-test standalone coordinator/inventory prototype remains present.
- Actual niri runtime code now has bounded renderer-context caches used by the
  configuration notification, hotkey overlay and MRU title/scope panels. Cache eviction releases old
  resources; equal scale/output keys never share textures between incompatible contexts.
- `niri msg rendering-info` reports the current backend's cached composition and
  scanout devices. It reports handoff as unimplemented rather than inferring support
  from connector presence. Headless/nested device identity remains explicitly unknown.
- A real nested niri instance served the new IPC request and the legacy output query,
  including 10 repeated queries, and then exited. The parent desktop was not restarted.
- Software EGL tests rendered the UI elements through independent contexts, including MRU title and scale changes.
- Resize snapshots now cache textures per context and scale, preserve separate privacy
  variants, reject non-finite/non-positive scales, and reject incompatible source GL
  textures before drawing. This provides fallback, not portable snapshot backing.
- Actual snapshot pixel tests passed on software EGL and both physical GPUs for
  normal, blocked-background and blocked-content variants, fractional/asymmetric
  scale changes, repeated context alternation, and incompatible-source rejection.
- Three local review patches have been packaged and checked for sequential application
  and equivalence to the complete diff. See `patches/README.md`.
- A source-linked paired-driver contract draft records NVIDIA entry points and the
  still-unresolved Intel/NVIDIA ordering, authority and recovery requirements.
  See `driver-handoff-contract-rfc.md`.
- A hardware test rendered those UI elements through both Intel and NVIDIA render
  nodes, verified EGL selected the requested node, and rejected software fallback.
  Pixel comparison against a reference also passed, with per-byte tolerance of 3.

## Validation checkpoint

- Default-feature `cargo check --locked --offline`: PASS on this renderer checkpoint.
- Compositor library suite without default features: 256 passed, 5 EGL tests ignored
  in the regular run. Four software EGL tests and the expanded physical two-GPU
  test passed when explicitly selected. See `validation/snapshot-*.log`.
- New IPC wire-format test: PASS; optional JSON-schema build: PASS.
- Hardware UI visibility and pixel-equivalence across both physical GPUs: PASS.
- Nested IPC and legacy-output compatibility: PASS.
- Strict Clippy finds existing `needless_bool` errors in unchanged upstream files.
  With only that lint allowed, all-target niri checking passes. Baseline files were
  verified byte-identical to HEAD. See `validation/niri-clippy-*.log`.
- Whole-workspace stable rustfmt reports differences only in unchanged upstream
  `src/protocols/foreign_toplevel.rs`; changed files are formatted. No unrelated
  formatting change was made. See `validation/renderer-format.log`.
- Current source and runtime evidence: `validation/runtime-results.json` and logs.
  Strict pixel comparison passed; this does not validate physical panel switching.

These tests do not validate physical MUX control, cross-driver handoff, automatic
policy, complete output-local composition, GPU reset or kernel-panic safety.

## Hardware evidence and constraints

Acer's official [PHN16-71 specification sheet](https://www.acer.com/nextatacer/mediacenter/20230420/2023_GPC_H2H_Spec_Sheet_0412-low-res.pdf)
advertises Advanced Optimus for the 1920 x 1200, 165 Hz panel option, and its
[GPU specification table](https://www.acer.com/ph-en/predator/laptops/predator-and-nitro-gaming-laptop-gpu-specs)
lists support for the RTX 4050 configuration. This is model-family evidence, not
proof that the current Linux firmware/driver path is usable.

Live ACPI namespace paths are `\_SB_.PC00.GFX0` and `\_SB_.PC00.PEG1.PEGP`.
The user supplied root-readable DSDT/SSDT copies. Nineteen tables passed length/checksum validation and individual offline disassembly. See `platform-acpi-findings.md` for verified ACPI identity and driver discovery mismatches.
There is a full NVIDIA source tree at `/usr/src/nvidia-620.70.06`. The running kernel is now `7.3.4-arch1-2`, matching installed headers. The earlier mismatch is resolved. The DRM handoff contract and
paired driver implementation are still absent from this work.

## Next implementation work

1. Cross-GPU pixel comparison is complete and passed. Preserve this regression test
   while extending renderer resources.
2. Continue the resource audit: screen transitions and closing-window captures
   retain raw GL textures. Resize snapshots now guard incompatible source textures,
   but their original captured contents are not portable. These fixes do not make
   output-local rendering correct by themselves.
3. Design portable snapshot backing and synchronization/lifetime handling before
   changing the primary render-node selection. Investigate retaining Smithay's
   reference-counted Wayland `Buffer` and importing into each target context rather
   than reusing raw `GlesTexture` values from another context.
4. Add per-output renderer initialization, composition/feedback selection and capture
   handling only once those resource paths have tests.
5. Continue the generic DRM/NVIDIA/Intel transaction implementation and KUnit/IGT
   work; hardware handoff must not be enabled by inventing capability evidence.

No maintainer messages or upstream submissions have been sent.

## NVIDIA driver continuation

An isolated source copy at `nvidia-driver-work` now implements a read-only initialized-MUX and route query in KAPI, plus a nonfatal DRM encoder diagnostic. It adds an ABI suffix and a guard before function-table writes, including null-version handling. The display-ID helper uses a defined unsigned shift for bit 31.

- Nine modified existing files matched the official 620.70.06 tag byte for byte.
- Actual query and ABI-guard host tests passed with ASan/UBSan and five negative controls.
- Changed KAPI units compile with warnings as errors; modeset core linking passed.
- Full module build passed against the current kernel. All five vermagic values match; hashes are in `validation/nvidia-built-modules.json`. The build includes objtool warnings, recorded in its log; it is not proof of runtime safety.
- Two review patches apply sequentially and reproduce all 15 source/doc/test files.
- No patched module has been installed or loaded. The initialized capability of this machine remains unobserved by the new query.

Firmware analysis found declared panel ACPI ID 0x8000A450, differing from NVIDIA's hard-coded 0x8001A420. The existing ACPI EDID helper also omits A450 and drops the caller's explicit ACPI identity. These are verified source mismatches, not yet a runtime diagnosis. Generic mapping and exact-ID EDID discovery are now a priority before actuator work.

The next concrete driver task is exact-ID ACPI EDID selection and verified mapping discovery. The current KAPI diagnostic must not be treated as proof that the existing map works on PHN16-71.

## Native mapping and exact-panel discovery continuation

The user ran the release-pinned read-only RM probe with sudo. The running driver returned display 0x2000 -> ACPI 0x8000A450, flags 0x80000001 (_DOD origin). The eligible-MUX query still returned insufficient permissions; switching capability remains unknown. Probe objects were explicitly freed. Raw evidence: `validation/live-rm-display-probe-root.log`.

The isolated driver now replaces the hard-coded map with a native firmware-origin map validated against current _DOD, including exact target, source origin, unique IDs, DOD index and single-subdevice checks. Exact ACPI identity is preserved through the OS EDID wrapper. DDC and DOD replies are validated before publishing data; failure lengths are zero, ambiguous selection is rejected, and allocated replies are freed.

Host ASan/UBSan tests passed for the actual DDC function and OS bridge, actual DOD function, native-map validation and actual initialization transport. Six DDC and five native-map negative controls were detected. Changed modeset discovery units pass strict compilation; kernel ACPI object and full module build passed. Build logs still include objtool warnings; no hardware safety claim follows from compilation.

A local alternate initramfs was built and extracted. All four included patched NVIDIA module hashes and both KAPI ABI tags matched. Installed modules, normal boot image and GRUB config were not changed by the agent. The user chose a controlled test boot now. See `boot-test/IN_FLIGHT.md` and its README. Keep that image/manifest stable until loaded module identities and actual boot diagnostics have been checked. Discovery initialization remains untested until those observations exist.

Boot identity verification uses loaded ELF build IDs. A pretest observation found nvidia-modeset srcversion matched despite different linked core code, so srcversion alone is insufficient. The manifest now contains expected ELF IDs; `boot-test/observe-boot.py` performs the read-only comparison. The most recent observation still shows the pretest boot and different loaded ELF IDs.


## First hardware discovery boot evaluated

The user installed the separate GRUB test entry and booted it. Loaded GNU ELF build IDs match all four expected modules. Boot ID is `01f22327-b1d8-4ac3-b388-e69664bcfc9e`, kernel `7.3.4-arch1-2`. The supplied log reports `NVKMS dynamic MUX not initialized` for all six NVIDIA display IDs, including panel ID `0x2000`. Intel card1-eDP-1 remains connected/enabled; NVIDIA card0-eDP-2 remains disconnected. No panic, oops or NVIDIA Xid error was found in that supplied log. Unsigned/out-of-tree taint and an ignored NVIDIA parameter are present. This is one successful discovery boot, not a safety guarantee or working Advanced Optimus.

Source review found GetValidMuxDpys ignores the eligibility query status. The follow-up now rejects all error replies even if their output mask is nonzero, performs no retry, and logs both success masks and failure status. Mapping, DOD, EDID and init failure stages gain release-visible diagnostics. Actual eligibility-body ASan/UBSan tests cover four error statuses across all 32 bits, success masks, zero and full masks, with a negative control. Mapping regression and five negative controls pass, strict object compilation and full modules build pass. Four review patches apply and reproduce 35 files. Patches 1 through 3 and the first boot image remain unchanged. A separate diagnostic-v2 image is being prepared. No physical switching was attempted.


## V2 hardware diagnosis and status-convention correction

All four v2 loaded ELF build IDs match. Boot ID: `af466956-4cf9-4765-9e86-82e8f7f189a9`. The eligibility query succeeds with mask `0x00002000`. DOD logs transport success, four output bytes and method status `0xffff`. Review of `disp_common_ctrl_acpi.c` confirms its success path copies data/length without setting outStatus; only method errors write that field. Our caller initialized outStatus to NV_ERR_GENERIC and then rejected the unchanged value. This is a bug in the new discovery caller and its overly idealized original transport double, not evidence that firmware rejected DOD.

The corrected caller initializes outStatus to NV_OK, still requires transport success, and still rejects nonzero method status, invalid lengths or invalid mapping. The test double now matches actual unchanged-success-field semantics. ASan/UBSan regression passes and detects reintroduction of the error sentinel. Existing five mapping negative controls, strict object, full module build and five-patch reproduction pass. Separate v3 image extraction/hash/ABI checks pass. No existing v1/v2 image was overwritten. V3 is unbooted. Intel eDP remains connected/enabled; no panic or oops was found in the supplied v2 log. No physical switch was attempted.


## Test-entry cleanup requested by user

The v3 installer now replaces recognized research test entries instead of accumulating entries. It removes the v1/v2 menu entries and marked generation hooks, preserves other configuration text, validates the candidate and retains backups. Unused old test images/kernels under /boot are archived only after the new configuration is installed. Original research artifacts are retained. Re-running v3 keeps one current entry. Retired v1/v2 installer commands forward to v3. Removal/preservation/idempotence/refusal cases and GRUB syntax pass in `validation/grub-entry-cleanup-tests.log`. Root installation remains for the user to execute; the agent has not modified the live GRUB configuration.


## V3 hardware milestone: initialized dynamic MUX observed

The user booted v3 and supplied `validation/discovery-diagnostic-v3-boot.log`. All four loaded GNU ELF build IDs match the v3 manifest. Boot ID is `c958b196-cdd2-40af-9887-73739d40820a`, kernel 7.3.4-arch1-2. The log at line 1165 reports `NVKMS dynamic MUX initialized for display 0x00002000; observed route integrated; coordinated DRM handoff not implemented`. Eligibility mask is 0x2000. Intel card1-eDP-1 is connected/enabled; NVIDIA card0-eDP-2 is disconnected. The DP-4 EDID warning precedes successful MUX initialization and does not by itself establish a remaining init blocker. No panic/oops/NVIDIA Xid was found in the captured log.

This is verified hardware discovery/initialization, not achieved Advanced Optimus. No physical switch, paired driver transaction, niri handoff or offload-overhead measurement has been performed. Preserve the working v3 image and loaded-identity evidence before developing the coordinated handoff.

The supplied log also reports Btrfs cumulative device error counter `corrupt 5433` for nvme0n1p4. Its age/cause and relation to any current activity are unestablished; do not attribute it to the test driver from this log.


## Niri compositor resources on both GPUs

After the verified v3 hardware initialization, the niri continuation now initializes compositor VBO resources and programs on every registered render node rather than only the primary GPU. Resource/program initialization checks existing EGL context state before allocating/compiling again. Custom open/close/resize shader reloads now visit every unique registered rendering node plus the primary node; an unavailable renderer is logged and does not abort updates on other nodes. Windowed/headless backends use their single renderer.

New pixel tests exercise the actual shader rendering path in independent contexts, differing colors on each GPU, repeat initialization preserving state, reload, invalid compilation retaining the working program, and per-context removal. The software EGL suite passed all five tests. The extended physical Intel/NVIDIA render-node test passed, rejecting software fallback and checking all three custom program types alongside existing UI/MRU/snapshot cases. The ordinary suite passed 264 tests with six ignored; the ignored tests are separately selected where appropriate. All-target Clippy passed with the pre-existing needless_bool lint allowed. Modified-file formatting and four-patch exact reproduction passed. Logs are listed under renderer_resource_continuation in validation/runtime-results.json.

This work does not select output-local rendering yet. Screen-transition/closing captures still retain context-local textures, so selecting a secondary composition renderer remains premature. Portable captures, DMA-BUF feedback, output identity, synchronization and the paired driver transaction remain. No active compositor was replaced and the boot-tested v3 driver image was not changed.


## Capture migration implemented and checked on Intel/NVIDIA

Closing-window and screen-transition captures now use CapturedTexture. The helper owns immutable capture backing and producer completion, keeps a bounded context-specific cache, copies a supported DMA capture once into a destination-local texture, and provides explicit source-context PBO preparation when direct DMA capture is unavailable. Source-context preparation queues a readback and EGL fence, flushes, then polls without a CPU fence wait; mapping and CPU allocation occur only after completion. Normal draws never trigger readback. Weak registry entries are pruned. Image dimensions, scales, GL texture limits, per-image bytes and total per-source fallback-preparation bytes are checked; CPU reservations are fallible. Privacy selection precedes transfer.

The first DMA-only hardware draft failed for the tested NVIDIA linear rendering allocation. Diagnostic traces retained the exact allocator failure and framebuffer-bind results; those experimental override runs are not counted as validation. A test-only redirect initially recursed through GBM and aborted its own process; a re-entry guard corrected it. A clean production test subsequently caught a raw-texture re-import orientation error. Preserving the source texture orientation, consistent with Smithay's multi-GPU copy code, fixed it.

The clean real-GPU run passed both directions, asymmetric pixels, cache reuse, closing waiting/custom-shader rendering, all screen-transition variants, both privacy mask policies, source renderer teardown, forced native GPU fence import and unexportable-fence rejection. For its 32x24 image, Intel used DMA with zero readback; NVIDIA used one 3072-byte PBO preparation. Further draws produced no readbacks. The software suite passed 6 tests, including explicit preparation, pending-fence polling and invalid geometry. Ordinary tests passed 264 with 7 ignored. The final edit after hardware execution only corrected construction of a software negative-Size fixture; production files and hardware test helpers are identical between the recorded source trees. Clippy with the existing needless_bool exception, modified-file formatting and five-patch/current-worktree equivalence all pass.

The machine rebooted while an earlier orientation-fix build was running. The handle and compiler disappeared and no test result was produced; this was an interrupted build. It was resumed after confirming that state. Current boot 1e59d745-caa2-40fc-9cb2-514c520e04e9 loads stock NVIDIA modules. Earlier successful v3 MUX initialization evidence is preserved in validation/v3-observation-c958b196-cdd2-40af-9887-73739d40820a.json and the original kernel log. The render-node tests do not rely on the MUX patch. No active compositor was replaced or physical switch attempted.

Remaining scope is unchanged: screenshot/resize capture integration, per-output composition and feedback, logical output continuity, paired Intel/NVIDIA kernel transaction and recovery, real panel handoff, automatic policy and avoided-copy measurements. The largest remaining component is the paired kernel transaction. Preparation statistics alone do not authorize a handoff or prove kernel safety. Exact results are in capture_migration_continuation in validation/runtime-results.json.

## Kernel concurrency audit and first KUnit execution

The isolated kernel transaction core now has regression coverage using actual
kernel workqueues, krefs, completions and mutexes. The paired hardware provider
is fake. Four defects found by source inspection were corrected: completion
signalling could be delayed past operation reuse; synchronous-return checking
and operation closure had a callback admission gap; invalidation during final
PRESENT could still be reported committed; and a successful pin with a NULL
opaque cookie did not invoke unpin. Commit and invalidation now share a final
locked decision point. Detected callback/return protocol conflicts retain pins
and suppress recovery pending verified reset.

The first expanded isolated UML run passed 14 cases with KASAN, lockdep,
atomic-sleep and work-object debugging configured. Cases include both route
directions, pure admission, all eight phase failures, bounded failed rollback,
stale identifiers, competing completion threads, late completion after observer
timeout, revoke/invalidation, caller reference release and NULL pin-cookie
balance. Exact source hashes are recorded in
`validation/dmux-kunit-final-manifest.json`; raw kernel output and configuration
are preserved. A separate four-vCPU x86 KCSAN run is being prepared and must not
be reported passed before its result is inspected.

The module builds against the installed 7.3.4-arch1-2 headers with W=1. It was
not loaded or installed. There is still no Intel/NVIDIA provider, shared DRM
UAPI, physical handover, automatic policy or avoided-copy measurement. Neither
these KUnit tests nor earlier GPU capture tests complete those requirements.

The NVIDIA actuator source audit additionally found that nvRmMuxSwitch started
AUX settling and DP link processing even after an RM failure. Local patch 6
returns before those actions on any error. Its actual-function ASan/UBSan fault
harness passes; a negative control restoring the old path fails as required.
Both directions, internal/external paths, success ordering, timeout/permission/
unsupported/invalid errors and ineligible requests are covered. All six patches
reproduce the current 37-file change set. Patch 6 is not in the v3 boot-tested
image and does not expose an actuator or solve firmware completion semantics.

The four-vCPU strict KCSAN run completed: all 14 coordinator tests pass with the
same core/test hashes as UML. Raw-log review found three KCSAN reports in
baseline Linux PS/2 and clocksource-watchdog functions, with no dmux frame.
This is not a clean whole-kernel sanitizer run. The raw reports are preserved;
the manifest explicitly records diagnostics_clean false. The runner now retains
raw logs/config automatically and fails its overall gate on kernel diagnostics
even when the KUnit summary is green. The NVIDIA module rebuild with patch 6
also completed successfully. No module or boot image was installed.

## Real paired DRM ownership layer

Added kernel-handoff/core/dmux_drm.c/.h and eight DRM integration cases. The
helper retains real file/device/master references, validates primary fops and
file identity, rejects render files, leases, wrong devices and split authority,
and gates operation admission with both master mutexes and unplug SRCU scopes.
Trylock contention unwinds with EAGAIN. A guard holds its own owner reference and
cannot be overwritten; final fput occurs outside locks. Permanent revoke must
be called by actual driver hooks; pointer equality cannot detect drop/reacquire
of the same master object.

The matching-header module builds with W=1. The expanded UML kernel passes all
22 tests with KASAN/lockdep and no diagnostic marker. New tests use real DRM
file/master objects, DROP_MASTER/SET_MASTER ioctls, an actual test-driver
master_drop callback, a constructed real empty lease and unplug. Actual i915/
NVIDIA hardware callbacks are still absent. The expanded SMP/KCSAN run remains
a separate result to inspect.

Source tracing confirms why ordinary driver calls cannot substitute for the
missing protocol: i915 switcheroo requires no open clients; normal Intel eDP
disable exits PSR and turns off the backlight; NVIDIA FreeDevice immediately
frees private KAPI objects not protected by drm_device references. The exact
integration boundary and required edits are recorded in
kernel-handoff/drm-integration.md. No module or boot image was installed.

The ownership implementation now requires a local DRM-core authority-generation
patch. drm_drop_master centrally increments a saturating master_epoch under
master_mutex, so same-object SET_MASTER cannot revive an old owner even without
a driver master_drop callback. U64_MAX rejects further owners. On stock kernels
without the patch, owner creation returns EOPNOTSUPP. The runner validates and
applies this patch to the disposable test source; all three original files match
the verified kernel.org 7.3.4 archive. The expanded UML run passes 24 cases with
KASAN/lockdep and no diagnostic marker, including hook-free reacquisition and
saturation. The matching-header module still builds but cannot authorize an
owner on that unpatched kernel. Latest SMP/KCSAN result uses the
`dmux-drm-epoch-kcsan` prefix. No runtime kernel or module was replaced.

Final ownership validation now passes 25/25 cases in UML/KASAN/lockdep and
25/25 on four x86 vCPUs with strict KCSAN, including the concurrent real
DROP_MASTER case. UML raw output has no diagnostic marker. The final SMP raw
log has two baseline reports in PS/2 and clocksource watchdog code, with no
dmux frames; its overall gate exits 3 and is not clean. Manifests distinguish
KUnit status from overall diagnostic-gate status. Current helper/test hashes
and all three patched DRM-core hashes match the executed builds. Detailed
machine-readable scope is in validation/drm-authority-results.json. Full
hardware implementation remains the active goal; no physical handover was
attempted and no runtime module was replaced.

## Upstream allocation-cleanup fix submitted

During the private-device lifetime trace, verified upstream main e6a2e015 has
the allocation-cleanup defect: FreeDevice(NULL) dereferences NULL, and semaphore
or GPU-open failure reaches GPU close without a successful open. A focused
standalone checkout and fix were created on fix/nvkms-kapi-allocation-cleanup.
The reproducer extracts the actual AllocateDevice/FreeDevice bodies and uses
ASan/UBSan with mocked external boundaries. Seven fixed cases pass, four
original-code failures are reproduced, and original RM/KMS/success controls
remain passing. Full modules build passes against 7.3.4-arch1-2.

At the user's explicit request, opened NVIDIA issue 1556 and PR 1557. Both were
verified OPEN; the PR is non-draft at e9d437730ce15d735fd916101f9774ac79f43e75.
They include reproducer code, commands, observed diagnostics, the proposed fix
and explicit host-test limits. No live-driver panic was induced or asserted,
and no module was installed. This allocation fix has not yet been ported into
the six-patch experimental NVIDIA series. The private lifetime reservation
API and actual Optimus handoff remain unimplemented. Exact links/results are
in validation/upstream-kapi-allocation-results.json.

## NVKMS private reservations and pre-teardown drain implemented

Ported the standalone PR 1557 allocation fix into the experimental series as
patch 7. Patch 8 adds retain/release/retirement queries and allocation-owner
retire-and-drain. pSema protects counts and retirement; a second semaphore waits
for the last borrowed reference outside that lock. New reservations are rejected
after retirement, saturation cannot wrap, and borrowed release cannot consume
the allocation-owner reference. Allocation failures unwind the drain semaphore.
FreeDevice remains synchronous. nv_drm_dev_unload now drains before fbdev and
DRM-private teardown, preserving callback targets until normal NVKMS close/flush.
This avoids deferring an NVKMS client past the lifetime of its DRM callback data.

Both KAPI headers and built modeset/drm modules use rfc2; old rfc1 and stock
function tables are rejected before writes. Eight sequential patches reproduce
the current 41-file change set. The v3 boot image remains unchanged. The upstream
allocation PR remains a separate focused checkout; the reservation API was not
added to that PR.

Eight host allocation/lifetime cases pass under ASan/UBSan, including second
semaphore allocation failure. The actual query/ABI guard and five negative
controls pass. Actual reservation function bodies are copied verbatim into
kernel tests with Linux semaphores/threads, a minimal device shape and a
destruction double. Six new cases plus prior tests pass 31/31 in UML/KASAN/
lockdep and 31/31 on four vCPUs with strict KCSAN. The latter reports one baseline
clocksource-watchdog race before the tests; overall gate exits 3. Current source
and function hashes match both runs. Full experimental NVIDIA modules build.

No code was installed or loaded and no panel switch occurred. Real provider
lookup/reservations, file/module/PM/framebuffer pins, actual reset/session/suspend
hooks and removal/event-worker integration tests remain. Intel PSR/AUX/panel
sequencing, peer grouping and physical switching are still unimplemented. If
firmware cannot finish or reset, retained references can block drain; no timeout
is treated as permission to free. See kernel-handoff/nvkms-private-lifetime.md
and validation/nvkms-private-lifetime-results.json for precise scope.
