# ACPI EDID fault tests

Run `python3 tests/acpi-ddc/run.py --negative-controls` in a prepared NVIDIA
source tree containing these changes and tests.

The runner extracts `nv_acpi_ddc_method` and `osCallACPI_DDC`, then compiles them
with ASan/UBSan and a simulated ACPI/kernel boundary. Cases cover device identity,
enumeration failures, malformed replies, output capacity and allocation cleanup.
Six generated negative controls check that broken variants fail.

These tests do not execute firmware or test teardown and PM races. The full
driver and the ACPI-enabled kernel object require separate build checks.
