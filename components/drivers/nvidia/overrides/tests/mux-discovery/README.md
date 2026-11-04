# Native mapping discovery tests

Run `python tests/mux-discovery/run.py --negative-controls`. The actual mapping implementation is linked directly with official NVIDIA headers. The actual `InitMuxAcpiMapping` transport function is extracted and linked against fault-injected RM controls. ASan/UBSan are enabled.

The positive fixture comes from the user's live privileged read-only RM query: display 0x2000, ACPI 0x8000A450, flags 0x80000001 (DOD origin). Tests also cover reordered DOD lists, full 16-entry maps, display bit 31, missing targets, wrong subdevices, aliases, duplicate IDs, stale entries, untrusted origins and cleared failure output. The transport double accepts only GET_ACPI_ID_MAP, EXECUTE_ACPI_METHOD with method DOD, and SET_ACPI_ID_MAPPING after successful validation. It rejects physical MUX commands and checks there are no retries.

Five negative controls must fail: accept missing targets, assume DOD index zero, accept duplicate DOD IDs, ignore subdevice mismatch and publish partial failed maps. These do not mutate production files.

The mapping setter updates existing driver lookup state; it is not a physical MUX switch. Tests mock the RM transport and cannot establish real firmware initialization success, concurrency safety or physical handoff.

`python tests/mux-discovery/switch-failure.py` tests the actual extracted
`nvRmMuxSwitch` function with RM success, generic error, timeout, permission,
unsupported and invalid-argument responses in both directions, for internal and
external outputs. No failure may start AUX delay, DP pulse or timer processing.
Success must preserve control/delay/pulse/timer ordering. Invalid states and
ineligible displays must not call RM. ASan/UBSan are enabled; the old unguarded
path is an assertion-failing negative control. This does not test real firmware
quiescence or supply the missing paired-driver coordinator.
