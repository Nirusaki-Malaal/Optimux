# Suspend callback gate tests

Run `python3 tests/suspend-preflight/run.py` in the prepared NVIDIA source tree.

The runner compiles extracted callback setters and preflight bodies with the
actual callback layouts under ASan/UBSan. It checks undersized-table rejection,
required preflight callbacks, result propagation and unregistration.

Symbol resolution, module loading, registration races and physical suspend are
outside this host test. Full module linking and kernel DRM/PM boundary tests
provide separate coverage.
