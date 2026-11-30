# NVIDIA display MUX discovery prerequisites

Baseline: official NVIDIA open GPU kernel modules tag `620.70.06`. Existing-file preimages and upstream comparisons are recorded in `../validation/nvidia-source-baseline.json`.

Apply in order:

1. `0001-display-id-unsigned-shift.patch`: defined display-bit-31 conversion in both header copies.
2. `0002-read-only-mux-discovery-and-abi-guard.patch`: initialized-MUX/route KAPI query, nonfatal DRM diagnostic, ABI tag and guard, host sanitizer/fault tests.
3. `0003-native-mapping-and-exact-panel-edid.patch`: firmware-origin native-map validation against current _DOD, replacement of the hard-coded map, exact ACPI identity through EDID lookup, complete DDC/DOD reply validation and fault tests.

4. `0004-mux-eligibility-error-handling-and-diagnostics.patch`: reject failed eligibility queries and preserve diagnostics.
5. `0005-acpi-method-success-status.patch`: match RM's unchanged-success outStatus convention.
6. `0006-mux-switch-failure-link-work.patch`: suppress link work after a failed switch.
7. `0007-kapi-allocation-cleanup.patch`: standalone allocation fix submitted as upstream PR 1557, with reproducer.
8. `0008-kapi-device-reservations-and-retirement.patch`: private references, pre-teardown drain, allocation tests and rfc2 ABI.
9. `0009-drm-endpoint-resource-pins.patch`: internal endpoint reservations retaining DRM files/devices, framebuffer, runtime PM and NVKMS lifetime; epoch recheck after PM resume.
10. `0010-drm-endpoint-publication.patch`: publish actual reservation callbacks through the optional DRM registry; withdraw before private teardown, with unplug in all-device removal.

`python verify_series.py` applies the contiguous ten-patch series in a temporary
tree/index and verifies all 43 changed files against the manifest AND current
worktree. It does not alter installed sources or drivers. Prior patches are
immutable; add_patch.py appends a scoped follow-up. The historical generators
refuse to overwrite earlier stages.

The current source is rfc2 and passes the full module build, eight host allocation
cases, ABI/query negative controls, and 31 kernel synchronization cases. The
strict SMP/KCSAN run has a baseline clocksource report, so its overall gate fails.
See ../kernel-handoff/nvkms-private-lifetime.md for exact scope. The boot-tested
v3 image contained patches 1-5 and is unchanged. No current source was deployed.

## Historical implementation notes

The notes below preserve earlier stages and their then-current validation state.
Claims that v3 was unbooted or that a smaller series was current are superseded
by the summary above and the original v3 boot evidence in validation.

## Evidence

The privileged read-only RM probe returned a native display 0x2000 -> ACPI 0x8000A450 mapping with flags 0x80000001 (_DOD origin). The eligible-MUX query was still denied. This is a verified mapping observation, not proof of switching capability; see `../validation/live-rm-display-probe-root.log`.

The new mapping code reuses that kind of firmware-origin relation, validates target/source/unique IDs/DOD index/subdevice constraints, and installs the verified DOD-origin mapping subset through the existing driver control. It does not substitute a new platform-specific literal. Failure or ambiguity stops initialization. Multi-subdevice NVIDIA adapters remain unsupported by this slice.

Exact-ID EDID lookup does not silently select another panel. No-ID callers require a unique recognized LCD candidate. Invalid replies do not publish partial or stale successful output. Firmware/GPU initialization is still unverified until the controlled boot produces actual diagnostics.

## Executed checks

- Actual KAPI query/ABI guard under ASan/UBSan: PASS, five negative controls detected.
- Actual kernel DDC function and OS bridge under host ACPI boundary doubles: PASS, six negative controls detected.
- Actual kernel DOD function under host boundaries: PASS.
- Actual map implementation and initialization transport under RM boundary doubles: PASS, five negative controls detected.
- Changed discovery modeset units and kernel ACPI object: compile PASS.
- Full five-module build for running kernel 7.3.4-arch1-2: PASS with objtool warnings. Latest module hashes: `../validation/nvidia-native-built-modules.json`.
- Local alternate initramfs build and extracted four-module hash/ABI verification: PASS.
- Sequential patch application and exact source reproduction: PASS, `../validation/nvidia-native-patch-series.log`.

Host body-extraction tests exercise actual implementation text with simulated boundaries. They are not KUnit, real ACPICA/firmware execution, suspend/removal race tests, physical switching or kernel-panic safety evidence. The ACPI-disabled stubs were updated but that kernel configuration has not been built.

## Hardware test state and scope

The user authorized a controlled test boot of the alternate image. The agent has not installed or loaded the modules, changed normal boot files or executed a physical switch. Keep the image stable until loaded module identities and diagnostics are evaluated. See `../boot-test/IN_FLIGHT.md` and `../boot-test/README.md`.

Patch 3 changes discovery and existing initialization, beyond patch 2's read-only query. No switching UAPI, PRE/SWITCH/POST sequence, cross-driver transaction, first-presentation confirmation, niri handoff or automatic policy has been added. The local `-display-mux-rfc1` KAPI tag must remain while the function-table layout differs from stock.


## Hardware result and diagnostic follow-up

The first controlled boot loaded all four expected ELF build IDs. NVKMS reported MUX not initialized on all NVIDIA display IDs; Intel eDP remained enabled. No physical switch was attempted. The absence of panic/oops in that captured boot log is not a general safety guarantee.

Apply `0004-mux-eligibility-error-handling-and-diagnostics.patch` after the three frozen baseline patches. It checks eligibility query status before accepting output and adds release-visible failure-stage diagnostics. Actual query-body fault tests under ASan/UBSan reject nonzero error masks across every display bit and detect a negative control. Mapping regression, strict object, full modules build and four-patch exact reproduction pass. `verify_series.py` now verifies all four patches and 35 files. Use `build_followup.py` to regenerate patch 4; `build_series.py` refuses to rewrite the frozen first three once patch 4 exists.

Separate diagnostic-v2 image and procedure: `../boot-test/diagnostic-v2/README.md`. Its extracted four-module hashes, ABI tags and forced-load configuration passed verification. It is not yet boot-tested.


## V2 hardware diagnosis and status-convention correction

All four v2 loaded ELF build IDs match. Boot ID: `af466956-4cf9-4765-9e86-82e8f7f189a9`. The eligibility query succeeds with mask `0x00002000`. DOD logs transport success, four output bytes and method status `0xffff`. Review of `disp_common_ctrl_acpi.c` confirms its success path copies data/length without setting outStatus; only method errors write that field. Our caller initialized outStatus to NV_ERR_GENERIC and then rejected the unchanged value. This is a bug in the new discovery caller and its overly idealized original transport double, not evidence that firmware rejected DOD.

The corrected caller initializes outStatus to NV_OK, still requires transport success, and still rejects nonzero method status, invalid lengths or invalid mapping. The test double now matches actual unchanged-success-field semantics. ASan/UBSan regression passes and detects reintroduction of the error sentinel. Existing five mapping negative controls, strict object, full module build and five-patch reproduction pass. Separate v3 image extraction/hash/ABI checks pass. No existing v1/v2 image was overwritten. V3 is unbooted. Intel eDP remains connected/enabled; no panic or oops was found in the supplied v2 log. No physical switch was attempted.

Patch 5 is `0005-acpi-method-success-status.patch`. Regenerate with `python build_followup.py --dod-status`; verify_series.py checks all five.

Patch 6, `0006-mux-switch-failure-link-work.patch`, suppresses AUX settling and
DP link work when RM reports a failed physical switch. A timeout does not prove
firmware quiescence or authorize a second operation. Success ordering remains
unchanged. This patch is local and is not part of the earlier boot-tested v3
image. `tests/mux-discovery/switch-failure.py` extracts the real function and
runs fault cases under ASan/UBSan; its negative control restores the old path
and must fail. Six-patch reconstruction also checks the current worktree bytes.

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


Patch 15, `0015-report-mux-drm-connector-identity.patch`, records the
attached DRM connector name, ID and type alongside the existing NVKMS
MUX diagnostic. The report is read-only and runs after successful
attachment. The object build and exact 15-patch reconstruction pass.
A controlled boot is required to collect this observation.

Patch 16, `0016-report-installed-native-panel-mapping.patch`, reports
the target display ID, ACPI ID and DOD index only after the existing
mapping validation and installation succeed. The pairing boot image
combines V3 patches 1 through 5 with patches 15 and 16. The full local
series and the separate boot image have distinct manifests.

Patch 17, `0017-preserve-mux-switch-submission-result.patch`, supplies
an internal result with raw RM status and a submission disposition.
The existing NVKMS boolean entry point is preserved. The completed
pairing boot image still uses its own earlier pinned patch list.

Patch 18, `0018-separate-mux-submission-and-link-training.patch`, keeps
destination AUX/link work outside the internal submit operation. The
separate discrete link helper requires a fresh discrete route reading.
The existing legacy ioctl maintains its previous behavior.

Patch 19, `0019-nvidia-guarded-source-disable.patch`, registers NVIDIA's
source-disable callback with the DRM coordinator. It guards the DRM state
swap and checks the NVKMS apply and exact flip completion afterward. A
post-swap failure requires independent recovery with the original scanout
state retained by the coordinator. See `validation/nvidia-guarded-disable-results.json`.

Patch 20, `0020-nvkms-paired-switch-submission.patch`, adds the internal
RFC5 KAPI switch entry point. It checks the selected internal display and
current route under NVKMS serialization and forwards the RM submission
disposition and status. The paired provider still needs to supply source
drain and admission before calling it, then verify the route separately.

Patch 21, `0021-nvidia-paired-endpoint-switch.patch`, registers NVIDIA's
firmware callback with the DRM endpoint registry. It validates the pinned
generation and the connector's attached display identity before calling the
RFC5 bridge.

Patch 22, `0022-nvidia-paired-route-readback.patch`, registers NVIDIA's
read-only route callback. It checks the same pinned generation and
connector identity as switch submission, and tries the NVKMS locks before
running either discovery or route readback.
