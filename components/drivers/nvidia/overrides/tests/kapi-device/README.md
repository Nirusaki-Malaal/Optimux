# Experimental KAPI device allocation and reservation checks

Run `python3 tests/kapi-device/run.py` from the experimental driver root.
This variant also covers allocation of the drain semaphore and balanced borrowed
references. It extracts the actual lifetime/allocation bodies and compiles them
with ASan/UBSan against minimal C types and mocked external boundaries. Its
semaphore double is sequential; concurrent kernel semaphore tests live in
`/mnt/files/optimus-research/kernel-handoff/core/dmux_nvkms_kunit.c`.

For the standalone upstream allocation bug and its original-code reproducer,
use PR https://github.com/NVIDIA/open-gpu-kernel-modules/pull/1557. This evolving
experimental copy is not the upstream PR and does not claim to reproduce live
GPU teardown or firmware behavior. No module is loaded by these tests.
