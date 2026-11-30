# Panel mapping tests

Run these commands in the prepared NVIDIA tree:

```sh
python3 tests/mux-discovery/run.py --negative-controls
python3 tests/mux-discovery/switch-failure.py
```

The mapping test links the implementation with NVIDIA headers and extracts the
`InitMuxAcpiMapping` transport body. Its simulated RM controls test ACPI identity,
DOD ordering, full maps, aliases, duplicates, stale entries and failed output.
The positive fixture is display `0x2000`, ACPI `0x8000A450`, flags `0x80000001`,
from the laptop's read-only RM query. Five negative controls must fail.

The failure test extracts `nvRmMuxSwitch`. It checks both directions, internal
and external outputs, RM errors and success ordering. Failed requests must not
start AUX delay, DP pulses or timer processing. ASan/UBSan are enabled.

The mapping setter changes driver lookup state, not the physical route. These
host tests do not establish firmware success, concurrency safety or a completed
panel handoff.
