# PHN16-71 ACPI display MUX evidence

Read-only offline analysis, 15 November 2026. No ACPI method was executed by this analysis. No MUX transition or firmware modification was attempted.

## Captured evidence

The user copied the system ACPI tables into `platform-acpi-tables.tar`. Nineteen top-level DSDT/SSDT tables passed ACPI header-length and checksum validation. Their hashes are in `validation/platform-acpi-tables.json`; the DSDT hash is `3ec07f538641f60442cd10915d729c16c9de23cdf2b4ad3c136ce3f97bed0791`.

ACPICA iASL 20260930 was built locally from official source commit `e85aa3bebaae81ed1e6d163511ac7e1eafe732cf`. Every table disassembled individually with exit 0. The combined-namespace disassembly failed with duplicate-name errors, including WMID/AEVD. Individual disassembly is the evidence used below; this is not a validated execution of the combined firmware namespace. External references and runtime fields remain unresolved.

## Definitions present in SSDT13

The relevant scope is `\_SB.PC00.PEG1.PEGP`:

| Evidence | Local source location | Interpretation |
| --- | --- | --- |
| `_DOD` returns `0x8000A450` for DISM 4 or 2 | `platform-acpi/SSDT13.dsl:3445` | Firmware display enumeration depends on a runtime field |
| `LCD0._ADR` returns `0x8000A450` | `platform-acpi/SSDT13.dsl:3472` | Actual declared internal-panel ACPI identity |
| `LCD0._DDC` returns `\E256` for DISM 4 | `platform-acpi/SSDT13.dsl:3595` | Firmware has an EDID path, conditional on runtime mode |
| `LCD0.MXDS` queries DMMP GPIO when its low argument nibble is zero; another branch writes GPIO | `platform-acpi/SSDT13.dsl:3603` | Query and physical-switch code are both present; do not treat arbitrary calls as read-only |
| `LCD0.MXDM` reads `\_SB.NVDP` for query; other branches update DISM and issue an SMI | `platform-acpi/SSDT13.dsl:3638` | Mode query and mode mutation differ; do not execute setter branches for discovery |
| MMID names `PI3DPX8121` and MXID returns its declared value | `platform-acpi/SSDT13.dsl:3428` and `:3660` | Firmware declaration, not an independently measured chip identity |

`NVDP` is a field of a SystemMemory operation region in `platform-acpi/DSDT.dsl:28484`. `DISM` and the GPIO identifiers are also runtime fields. Offline disassembly cannot prove their current values, that `_DDC` currently returns valid EDID, or that retained-frame switching will work.

## Mismatches in NVIDIA 620.70.06

1. `src/nvidia-modeset/src/nvkms-rm.c:5610` installs a hard-coded map using ACPI ID `0x8001a420`, display ID `0x1000`, DOD index 0. The captured firmware declares `0x8000a450` instead. Replacing only the ACPI literal would still leave the NVIDIA display ID and DOD relationship unverified.
2. `kernel-open/nvidia/nv-acpi.c:807` implements the ACPI EDID read helper. It scans immediate device children and recognizes only low-word IDs 0110, 0118, 0400 and A420. The laptop's A450 identity is absent.
3. `src/nvidia/arch/nvalloc/unix/src/os.c:3339` accepts an ACPI ID in `osCallACPI_DDC`, but the current OS helper call drops that ID. Correct mapping therefore cannot by itself fix exact EDID device selection.
4. `kernel-open/nvidia/nv-acpi.c:1199` finds the MUX device by exact `_ADR` equality when executing MXDS/MXDM. The wrong map is relevant to that path too.

These source and firmware mismatches are verified. Runtime failure of the loaded NVKMS MUX initialization has not yet been observed directly. The patched read-only KAPI diagnostic is compiled but not loaded, so it cannot yet confirm initialized capability on this machine.

## Required next discovery change

Prefer explicit ACPI identity throughout EDID and MUX discovery. Preserve legacy EDID callers only through a clearly defined fallback when no explicit identity is available. Derive and validate display-to-ACPI correspondence rather than matching a laptop model or replacing one hard-coded constant with another.

The driver already defines a read-only RM `NV0073_CTRL_CMD_SYSTEM_GET_ACPI_ID_MAP`; investigate whether its initialized mapping is usable before issuing any SET mapping command. If it is absent or ambiguous, enumeration must return unknown/unsupported until a reliable relation is established. A single ACPI panel and a single NVIDIA eDP connector are useful constraints but not sufficient proof of a cross-driver panel route.

Tests must cover exact-ID selection among multiple panel-like children, legacy fallback, no matching child, duplicate/ambiguous IDs, invalid `_ADR`, failed/empty EDID, mode-dependent `_DOD`, mapping inconsistencies, and no invocation of MXDS/MXDM setter branches. Kernel ACPI mocks plus a controlled read-only hardware observation are needed; static firmware analysis alone does not satisfy these tests.

The current patch series intentionally has no mapping or actuation change. See `patches-nvidia/README.md` for compiled read-only discovery prerequisites and test boundaries.

## Live mapping and implementation checkpoint

The user's privileged read-only RM probe returned display 0x2000 -> ACPI 0x8000A450 with flags 0x80000001 (DOD origin). The source hard-coded map is therefore unnecessary for deriving this relation on the observed machine. The eligible-display query remained denied even for that privileged query client; do not infer switching capability. See `validation/live-rm-display-probe-root.log`.

The isolated driver now validates the native firmware-origin map against a fresh _DOD enumeration and derives DOD indices, rejecting ambiguity or mismatches before installing driver lookup state. The EDID path preserves exact identity and validates replies; DOD enumeration rejects truncated/partial identifiers. This is compiled and host-fault-tested, with an alternate initramfs prepared. Actual initialization remains pending the user-authorized controlled boot, as recorded in `boot-test/IN_FLIGHT.md`.

## Panel pairing evidence on BIOS V1.20

The current Intel eDP connector exports a firmware-node link to
`\_SB_.PC00.GFX0.DD1F`. The NVIDIA PCI function links to
`\_SB_.PC00.PEG1.PEGP`, and its ACPI namespace exposes `LCD0`. The
NVIDIA DRM connector has no firmware-node link. DRM connector IDs 512 and
846 are observations for this boot and can change on re-registration.

The saved DSDT EC methods `_Q8E` and `_Q8F` each send the same
brightness notification to either DD1F or LCD0 depending on DPLM. This is
firmware evidence of a relationship between the two ACPI objects. The
saved NVIDIA probe associates display 0x2000 with LCD0's address 0x8000A450.
The V3 boot observed that display's initialized MUX on the integrated
route. The saved tables and current live paths are separate sources.
Recheck table identity on any later controlled boot.

NVIDIA patch 15 moves the MUX observation after successful DRM encoder
attachment and includes the connector name, object ID and type. It holds
a connector reference while querying NVKMS outside the DRM configuration
mutex. The affected object compiled with W=1 against the running kernel's
headers. The new diagnostic has yet to run on physical hardware.

A same-boot check needs the patched module build IDs, the validated native
NVIDIA ACPI map and initialized MUX result, the attached NVIDIA DRM
connector ID on that PCI function, and the Intel connector firmware node.
Bind the observations to the current connector objects and reject
ambiguity. Treat this as a candidate pairing until a controlled physical
transition verifies both routes. A model name, eDP suffix, a copied EDID
or a DRM object ID from an earlier boot cannot authorize a switch.

See `validation/panel-pairing-evidence.json` for live paths and evidence hashes.
