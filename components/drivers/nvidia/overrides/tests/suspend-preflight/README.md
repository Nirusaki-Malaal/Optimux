# Suspend callback gate checks

Run `python3 tests/suspend-preflight/run.py` from the NVIDIA work directory.
The script compiles verbatim extracted callback setters and preflight bodies,
using the actual callback struct layouts, with ASAN and UBSAN. It checks that
legacy registration refuses an undersized table without reading it, a new
registration requires a preflight, accept/refuse results propagate, and
unregistration restores the no-callback state.

This does not test symbol resolution, module loading, callback registration
races, NVRM power management, physical suspend or display handoff. Full module
linking and the KAPI ABI/version tests are separate checks. The kernel boundary
suite tests the actual DRM gate and publication bodies with real DRM/PM/file/FB
primitives and explicit hardware doubles.
