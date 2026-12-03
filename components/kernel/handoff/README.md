# Kernel handoff

The coordinator serializes panel handoffs, retains resources through asynchronous
work and supports bounded recovery. The current stock-kernel implementation is
under [stock-kernel](stock-kernel/README.md).

| Directory | Contents |
| --- | --- |
| `core` | Transaction engine, DRM ownership, platform provider and manual UAPI |
| `stock-kernel` | External registry, module preparation, image audit and VM tests |
| `tests` | Source-boundary and ABI regression helpers |

The Intel module overlay lives in `components/drivers/i915`. The old full-kernel
patch series and custom-kernel build workflow have been removed. Installation
uses modules for the matching stock kernel; it does not rebuild the kernel image.

## Transaction rules

- One transaction owns the group until cleanup or verified reset retirement.
- Callbacks run outside the group mutex. A provider cannot wait synchronously
  for its own transaction from a callback.
- Observer timeout does not cancel submitted hardware work or release its pins.
- Authority and topology are revalidated before publication.
- An uncertain hardware outcome enters a held state and retains resources.
- Reset retirement requires completed quiescence and a known safe route.

Resource ownership and locking are documented in the headers beside each API.
The coordinator cannot infer that two GPUs share a panel; the platform provider
must establish the firmware and connector pairing.

## Validation

Component tests cover serialization, callback completion, timeouts and lifetime
rules. Virtual DRM tests use the real registry and coordinator with virtual
endpoints. Root-boot tests use the actual initramfs and disposable NVMe storage.
Physical acceptance is recorded separately in the current implementation status.
