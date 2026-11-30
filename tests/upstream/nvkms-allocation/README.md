# NVKMS allocation reproducer

These files belong in `tests/kapi-device/` of the upstream-fix NVIDIA checkout.
Run there, with the baseline revision available locally:

```sh
python3 tests/kapi-device/run.py --baseline e6a2e01579fbbd1ca2ed43fef2ee2589e9bd8bd9
```

Python 3, Git and a C compiler with ASan/UBSan are required. No GPU or root access
is needed. Running the archived script directly from this component directory
is not supported; it expects the full upstream tree and Git history.

The runner extracts the actual `AllocateDevice` and `FreeDevice` bodies from the
working tree and baseline revision. Simulated allocation, semaphore, GPU and
RM/KMS operations provide fault injection. No implementation copy is embedded.

The baseline must fail on device allocation, semaphore allocation, GPU-open
failure and `FreeDevice(NULL)`. The fixed tree must handle those cases and keep
references balanced through success and RM/KMS failures. Each case runs in its
own process. Missing expected diagnostics and unexpected failures fail the run.

Minimal host types are not a production ABI. Passing this test does not establish
kernel, firmware or proprietary-driver behavior, and no live panic is claimed.
