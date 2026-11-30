# ACPI DOD fault tests

Run `python3 tests/acpi-dod/run.py` in a prepared NVIDIA source tree containing
these changes and tests.

The runner compiles the actual ACPI-enabled DOD body with ASan/UBSan and a host
boundary shim. It checks package validation, response bounds, truncation,
allocation cleanup and unchanged output on failure. Empty valid packages remain
valid enumerations; MUX initialization rejects them separately.

No hardware ACPI method runs. Kernel, firmware and ACPI-disabled configuration
checks are separate.
