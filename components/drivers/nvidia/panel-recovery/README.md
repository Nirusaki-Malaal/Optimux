# Native panel link recovery

The retained NVIDIA MUX route can outlive a compositor's scanout. The observed
logout failure was Weston starting on NVIDIA, finding eDP disconnected and
exiting with “Could not enable any output”.

The patch rechecks the physical MUX route when an internal NVIDIA panel detects
as disconnected. A discrete-owned link can be restored and detected again.
Connected links remain untouched. Integrated, unknown, held and uncertain
routes retain their refusal paths; this does not issue a MUX switch.

`apply.py` checks reviewed source hashes before applying the patch. Stock-kernel
preparation invokes it after the RTD3 backport. It targets the existing Optimux
620.73.04 source and fails on unknown contexts.

`test.py SOURCE` executes the extracted NVKMS function with explicit DP/RM test
doubles. It verifies recovery, connected-link idempotence and refusal guards.
This is a unit regression test, not a hardware reproduction or an upstream
bug report. The external modules compile against the stock kernel. Physical
SDDM return after logout still needs testing after the candidate is loaded.
