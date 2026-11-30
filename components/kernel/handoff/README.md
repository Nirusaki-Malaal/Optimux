# Kernel handoff

The coordinator serializes panel handoffs, retains resources through asynchronous
work and supports bounded recovery. The current stock-kernel implementation is
under [stock-kernel](stock-kernel/README.md).

| Directory | Contents |
| --- | --- |
| `core` | Transaction engine, DRM ownership, platform provider and manual UAPI |
| `registry` | Baseline endpoint registration contract |
| `i915` | Intel resource reservations and lifecycle gates |
| `stock-kernel` | External-module adaptation, image audit and boot tests |
| `patches` | Earlier DRM/i915 integration series |
| `tests` | Source-boundary and ABI regression helpers |

The baseline sources retain the earlier DRM-core integration. The stock SDK
adapts them to driver-owned state and a separately named registry without
changing DRM-core structures.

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
