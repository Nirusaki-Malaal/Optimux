# ACPI DOD fault tests

`python tests/acpi-dod/run.py` extracts the actual ACPI-enabled DOD function and compiles it with a host boundary shim under ASan/UBSan. It checks full-package validation, response bounds, 64-bit values that would truncate to valid IDs, no partial output on malformed later entries, allocation cleanup and zero output length on error. Empty valid packages remain valid empty enumerations; MUX initialization rejects them separately.

No ACPI method is executed on hardware. This does not replace kernel/firmware testing or an ACPI-disabled kernel build.
