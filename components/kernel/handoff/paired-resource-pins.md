# Paired endpoint resource acquisition

`dmux_drm_pins_get` connects the paired DRM ownership component to sleeping
driver resource acquisitions. It does not switch hardware or register a capable
hardware provider.

The caller supplies exactly two distinct owned endpoints with live framebuffer
and callback-data references. The helper validates both endpoints against the
paired owner under its real master locks and unplug SRCU scopes, captures each
authority epoch, and selects the owner's actual files by device identity. Input
order can differ from the owner's internal lock order.

Both callback modules are retained before either acquisition. Master locks and
SRCU scopes are released before driver callbacks, PM resume, allocation or
cleanup. The NVIDIA endpoint callback can therefore perform its existing
pre-PM authority check, sleeping PM resume, post-PM authority check and private
NVKMS reservation. Its framebuffer, file, DRM device and power references remain
held until endpoint cleanup.

After both acquisitions the helper rechecks the paired owner. A master change
on the first device while acquiring the second prevents publication, including
same-master drop/reacquisition without a driver revoke hook. The final guard
also rejects unplug or explicit owner revocation. Every failure unwinds acquired
endpoint pins in reverse order, then callback modules and the paired owner.
The owner stays alive throughout endpoint cleanup even if the initiating caller
has already dropped its own owner reference.

The callback descriptor is an internal trusted driver interface. The caller
must keep descriptor data and incoming resources alive for the pins lifetime.
A callback must return NULL output and undo partial acquisitions on failure.
Callbacks cannot issue PRE/SWITCH/POST or otherwise mutate the route here.
Successful acquisition proves retained resources and authority at the final
check, not continuing permission. Every hardware operation must separately
linearize authorization, topology and driver lifecycle admission.

## Validation

`validation/dmux-paired-pins-final-kasan-*` records 47 passing kernel cases
with KASAN and lockdep enabled and no diagnostic markers. Nine new pair cases
exercise both endpoint orders, reverse cleanup, first/second acquisition errors,
revocation before callbacks, peer master change, unplug after acquisition,
epoch-only revalidation and independent owner lifetime.

The endpoint callbacks in these tests copy the actual NVIDIA reservation
function bodies verbatim. They use real DRM files, framebuffer references,
runtime-PM accounting and master ioctls on test DRM devices. NVKMS is a boundary
double. These are not tests of Intel's real driver, actual NVIDIA removal,
suspend/reset, firmware calls or physical panel handoff. SMP/KCSAN results must
be reviewed separately from this KASAN result.

`validation/paired-pins-final-module-build.log` records a successful W=1 module
build against installed 7.3.4-arch1-2 headers. The ninth NVIDIA patch packages
the previously unrecorded endpoint helper. All nine patches reproduce 42
changed source files; no earlier patch or boot-tested v3 image was rewritten.

## Next driver integration

Intel needs its own endpoint callback and a private-lifetime admission/drain
boundary before teardown. Merely copying the NVIDIA callback or keeping a DRM
reference is insufficient. In the matching Linux source,
`i915_driver_unregister` disables runtime PM and unregisters display resources
before `drm_dev_unplug`; an unplug-only guard therefore starts too late to
protect those resources. Its admission must close before that teardown starts.

The next implementation must pair that lifecycle boundary with tracked Intel
runtime-PM wakerefs and framebuffer lifetime, and exercise removal, suspend and
reset interactions before registering real endpoint capabilities. Firmware
peer identity and Intel PSR/AUX/panel sequencing are still required before
physical handoff. No actual i915/NVIDIA paired provider is registered yet.

## Strict SMP diagnostic review

All 47 cases pass with four vCPUs, strict KCSAN and lockdep. The whole-kernel
diagnostic gate exits 3 because KCSAN reports `capable / kthread_is_per_cpu`
during fixture `drm_file_alloc`. The matching source writes PF_SUPERPRIV to
current task flags while scheduler code checks the task's PF_KTHREAD bit.
The report names fixture setup, not a paired acquisition function. It is not
a clean KCSAN result and has not been hidden or suppressed. Raw stacks and
configuration are preserved in `validation/dmux-paired-pins-final-kcsan-*`;
`validation/paired-resource-pins-results.json` links the current source hashes
and both diagnostic gates. No upstream issue or message was created.
