# Hardware profiles

Profiles hold board and firmware identity, ACPI endpoint pairing, driver roles
and shell output aliases. The coordinator uses a generated, compiled allowlist.
Packaging and session startup use the same JSON data.

Only `acer-phn16-71-v120` is hardware-validated. The current backend is
`intel-nvidia-blanking-v1`, with i915 and NVIDIA endpoints. AMD, Intel xe and
different firmware sequences require another reviewed backend implementation.

## Check another PHN16-71 variant

Run `optimux compatibility` for a readable report, or add `--json` to export
review evidence. Firmware tables may require root read access. The check reads
DMI, PCI/sysfs and ACPI table bytes; it does not open GPU device nodes, evaluate
ACPI methods or request switching. It shares table and method hashes rather than
raw firmware or machine serial numbers.

The `reference/` directory contains static method fingerprints from Acer's
official BIOS 1.18 package. Matching code is evidence for reviewing a sibling
variant, including the i7-13700HX/RTX 4060 model. It does not establish AML
namespace identity, runtime GPIO values, panel wiring or physical correctness.
Reference data never enters the kernel allowlist. KWin recovery and sleep/wake
acceptance remain required before advertising support.

## Add a platform

1. Add a JSON file under `profiles/` with a unique ID and exact DMI identity.
2. Record the actual ACPI GPU/panel paths, panel address and firmware table
   lengths/SHA-256 hashes. Establish that both endpoints drive the same panel.
3. Select the supported backend. `route_readback` is either `null` or the
   reviewed read-only `acer-mxds-zero` operation. Profiles cannot supply arbitrary
   ACPI method names or firmware writes.
4. Generate the kernel allowlist and rebuild the external coordinator modules.
5. Build a userspace bundle with `--platform-profile /path/to/profile.json`.
6. Validate both physical routes, image/input, recovery and lifecycle behavior
   on that hardware before advertising support.

```sh
python3 components/platforms/generate_kernel.py --output components/kernel/handoff/core/dmux_platform_profiles.h
python3 components/platforms/generate_kernel.py --output components/kernel/handoff/core/dmux_platform_profiles.h --check
python3 -m unittest discover -s tests/platforms -v
```

DMI collisions, unknown backends and missing fingerprints are rejected. niri
matches endpoint driver and ACPI identity, so PCI addresses and DRM card numbers
are not part of the profile. Kernel admission still checks exact firmware and
panel identity. Adding a JSON file does not enable unreviewed firmware operations.

Existing `phn16` kernel symbol names remain as compatibility wrappers. The
transaction ordering is the existing Intel/NVIDIA blanking backend; it is not a
generic firmware sequence for every laptop.
