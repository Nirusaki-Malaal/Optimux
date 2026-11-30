# Read-only MUX query tests

Run `python3 tests/display-mux/run.py --negative-controls` in the prepared NVIDIA
tree. Generated driver headers and a C compiler with ASan/UBSan are required.

The runner builds the actual query and ABI guard against driver headers. A
simulated ioctl transport accepts only `QUERY_DISP` and `GET_MUX_STATE`. Cases
cover invalid inputs, discovery failures, unknown routes, all 32 display bits
and writes beyond older function tables. Five negative controls must fail.

The makefile is dry-run to obtain build flags. Outputs stay in the test build
directory and temporary mutation directories. No device is opened or module
loaded. Firmware, locking, suspend and physical switching need separate tests.
