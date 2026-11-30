# ACPI EDID fault tests

Run `python tests/acpi-ddc/run.py --negative-controls` from the source root. The runner extracts the actual ACPI-enabled `nv_acpi_ddc_method` and `osCallACPI_DDC` function bodies and compiles them with a host ACPI/kernel boundary shim under ASan/UBSan. It does not maintain a second implementation of the algorithms.

The shim injects missing/duplicate/malformed device identities, enumeration failures and a non-progressing iterator, missing methods, failed/allocated ACPI replies, wrong object types, empty or malformed lengths and insufficient output capacity. Checks cover exact A450 selection despite an earlier A420 child, all legacy fallback IDs, unique ACPI LCD type fallback, no fallback for a missing explicit ID, complete allocation cleanup and unchanged guarded buffers on helper failure. The real OS bridge is checked for identity preservation and error propagation.

Six generated negative controls must fail an assertion: discard identity, choose the first panel, accept malformed replies, retain stale output length, leak failed replies and ignore output capacity. Production files are not mutated.

This is host fault testing of actual function bodies with simulated kernel/ACPI APIs. The ACPI-enabled kernel object and full driver must also compile. These tests do not exercise ACPICA, real firmware, driver teardown/PM races or the ACPI-disabled kernel configuration.
