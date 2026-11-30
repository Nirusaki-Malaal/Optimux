# Read-only display MUX query tests

`python tests/display-mux/run.py --negative-controls` builds the actual query and ABI guard against this source tree's real headers, using AddressSanitizer and UBSan. The only mocked boundary is the NVKMS ioctl transport. No device is opened and no kernel code is loaded.

The transport double rejects any command other than QUERY_DISP and GET_MUX_STATE. Tests cover null/invalid inputs, missing device state, multi-bit and nonexistent display handles, discovery failure, uninitialized MUX, failed/unknown route observations, and all 32 display bits in both physical-route states. ABI tests use allocations smaller than the new function table to detect writes beyond the existing version pointer before mismatch rejection.

Five generated negative controls must fail with the relevant assertion or UBSan diagnostic: treating uninitialized displays as supported, accepting a multi-display handle, inventing a route for unknown state, restoring the signed high-bit shift, and accepting a stock ABI.

These are host unit/fault tests of real implementation code. They do not test firmware, actual NVKMS locking, suspend/removal races, physical MUX transitions or kernel-panic recovery.

The script uses a dry-run of the existing NVIDIA makefile to obtain include paths and defines; generated NVIDIA headers must be available. It writes only its own `tests/display-mux/build` directory and temporary mutation directories.
