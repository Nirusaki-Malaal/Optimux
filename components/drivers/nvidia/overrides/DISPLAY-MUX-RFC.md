# Local read-only display MUX discovery RFC

Baseline: NVIDIA open GPU kernel modules 620.70.06. All nine modified existing source files were compared with the official tag and matched byte for byte before patching; see `../validation/nvidia-source-baseline.json`.

This source copy is isolated from `/usr/src/nvidia-620.70.06`. It adds an internal KAPI query and a DRM encoder-creation diagnostic, not physical switching, a coordinated DRM UAPI, or automatic policy.

## Behavior

`getDisplayMuxInfo(device, display, info)` asks existing NVKMS QUERY_DISP for its initialized dynamic-MUX set. It rejects invalid/multi-bit/absent display handles, and never infers capability from connector presence. Once initialized capability is known, GET_MUX_STATE observes the route. A failed/unrecognized route query remains UNKNOWN. A failed capability query returns false with reset output fields; a valid display outside the initialized set returns true with initialized=false. Callers must retain the live device.

The implementation uses the existing PM-lock try-query entry point. This avoids waiting to acquire that read lock, but does not guarantee a bounded firmware operation or an atomic multi-query topology snapshot. There are no PRE, SWITCH, POST, link-training or modeset calls in the query implementation.

At encoder creation, nvidia-drm logs initialized capability and its route observation. Discovery failure is nonfatal and only diagnostic. This observation is not a logical panel-group identity or authorization to actuate a switch. There is no userspace switching entry point.

## ABI and boundary safety

The KAPI function table is extended, so both copies of its header and nvidia-drm's expected ABI are updated. The local `-display-mux-rfc1` ABI suffix rejects stock/patched mixing before table writes. The version gate also handles a null version pointer. Do not remove this guard while retaining a table-size change. An eventual upstream release would need its agreed ABI/version handling.

The display-ID conversion helper uses an unsigned shift so display bit 31 is defined. Its mirrored header is updated too. Sanitizer tests cover every bit and verify that restoring the signed shift is detected.

## Validation boundaries

See the logs and `tests/display-mux/README.md`. Host fault tests, strict compilation of changed KAPI units, modeset-core linking and kernel-wrapper compilation have passed. The full five-module build also passed against 7.3.4-arch1-2; hashes and vermagic values are recorded in `../validation/nvidia-built-modules.json`. Objtool warnings appear in the full build log and have not been validated away by runtime testing. Whole-source warnings-as-errors encountered existing unused-but-set-variable errors in `src/common/modeset/timing/nvt_edidext_861.c`; changed KAPI units pass that setting.

The live kernel was rechecked and is now 7.3.4-arch1-2, matching installed headers. That resolves the earlier mismatch. No patched module has been installed or loaded. Offline ACPI analysis subsequently found the laptop uses panel ID 0x8000A450, which differs from the existing hard-coded 0x8001A420 mapping; the legacy EDID selector also omits A450. See `../platform-acpi-findings.md`. A subsequent discovery slice now validates the native firmware-origin map and current _DOD before installing driver lookup state; it also preserves exact identity through EDID lookup. See the continuation section below. The physical panel remains on Intel.

This patch supplies a discovery prerequisite. Paired Intel/NVIDIA quiescence, AUX/PSR/link ordering, transaction authority, resource lifetime, recovery and first-presentation confirmation remain required before any physical actuator can be connected. See `../driver-handoff-contract-rfc.md`.

## Native mapping and exact-panel continuation

A live privileged read-only RM query returned display 0x2000 -> ACPI 0x8000A450 with flags 0x80000001 (DOD origin). The eligible-display query remained denied, so physical capability is still unknown.

Internal MUX initialization now queries the native map and current _DOD, validates target/source/uniqueness/index/subdevice relationships, and installs the verified DOD-origin mapping subset using the existing driver mapping control. It does not replace the old constants with new constants. Unsupported/ambiguous cases stop initialization. Multi-subdevice NVIDIA adapters are explicitly rejected by this slice.

The OS EDID path now retains the supplied ACPI identity. Explicit-ID lookup never falls back to another panel. Calls without identity require a unique recognized LCD candidate; ACPI display-type classification supplements legacy identifiers. DDC and DOD object/length/type validation prevents partial or stale successful output, and failure allocations are freed. The ACPI-disabled stubs clear output lengths, but that kernel configuration has not been built or runtime tested.

This changes discovery and existing driver initialization, beyond the earlier read-only query slice. No physical switch UAPI or PRE/SWITCH/POST path is added. Host tests use actual C implementation/function bodies with boundary doubles, not real ACPI/firmware execution. Full modules and an alternate local initramfs build successfully; the extracted image matches the four module hashes and KAPI tags. Hardware initialization observations are pending a user-authorized controlled test boot. No kernel-panic safety guarantee is claimed.
