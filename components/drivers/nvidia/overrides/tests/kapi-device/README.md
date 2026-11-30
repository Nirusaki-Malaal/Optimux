# KAPI lifetime tests

Run `python3 tests/kapi-device/run.py` in the prepared experimental NVIDIA tree.

The runner extracts allocation and lifetime bodies and compiles them with
ASan/UBSan, minimal C types and simulated external operations. It checks drain
semaphore allocation and balanced borrowed references. The semaphore double is
sequential; concurrency requires the kernel boundary suite.

The standalone upstream allocation fix is
[NVIDIA PR 1557](https://github.com/NVIDIA/open-gpu-kernel-modules/pull/1557).
This experimental variant is separate. It does not load a module or exercise
firmware and live GPU teardown.
