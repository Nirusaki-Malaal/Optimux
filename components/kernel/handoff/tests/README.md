# NVIDIA PM source-body checks

- `python3 kernel-handoff/tests/nvidia_pm_paths.py` executes actual NVRM PCI
  suspend/resume, global procfs suspend/resume and PMops wrapper bodies in 14
  fault scenarios. Hardware power, callbacks, locks and UVM are doubles. Tegra
  GenPD code is excluded. These checks establish control flow, not hardware
  recovery or concurrency correctness.
- `python3 kernel-handoff/tests/nvidia_resume_result.py --negative-controls`
  executes actual NVKMS restore iteration, the OS forwarding wrapper and KAPI
  completion body with EVO hardware operations and receiver doubles. It covers
  mixed restoration success/failure, nested resume and the no-callback case.
  Two mutations must fail: swallowing a restore failure and forwarding success
  regardless of the captured result.

Both scripts compile with ASAN and UBSAN and record source/body/harness hashes.
The kernel boundary suite separately executes the actual DRM callback bodies,
including rejection of failed or intermediate resume completion and publication
only after successful final completion. That suite uses real DRM/files/PM/FB
primitives with explicit driver hardware doubles.

The global procfs resume source currently logs per-device resume failures but
returns NV_OK. Its unresolved device callback keeps admission closed in these
checks. The source-body test is not evidence that this error has occurred on
real upstream hardware. Error propagation/retry and a real runtime reproduction
remain outstanding; do not open an upstream issue based on these doubles.

Nothing here loads modules, suspends the machine, toggles a MUX or proves
session continuity or avoided copies.
