# Intel endpoint integration

Intel reservations retain the framebuffer, DRM file/device and runtime-PM
reference while the private lifetime gate is borrowed. Generation checks reject
pins invalidated by suspend, retirement or lifecycle changes.

## Lifetime

Initialize the gate before DRM publication. Publish after resources are ready.
Removal closes admission, withdraws the endpoint and drains borrowers before
private display/PM teardown. System suspend refuses active borrowers rather
than waiting for work that may already be frozen.

Sleeping PM acquisition occurs outside paired master locks. Authority and the
gate generation are checked again afterwards. Failure unwinds all acquired
resources.

## Stock-kernel adaptation

The stock port keeps authority in the driver, records PSR exit in Intel CRTC
state and checks exact commit identity under the CRTC lock. New state starts
with no completion evidence.

AUX ownership is stored in Intel DP state and protected by the existing AUX
mutex. Hold and try-release return `EAGAIN` on contention. Release checks the
owner before reopening transfers. Hardware-initiated PSR/AUX activity must be
quiescent before reservation.

See `stock-kernel/prepare-i915.py` for the adaptation and the source headers for
lock ordering and error codes.
