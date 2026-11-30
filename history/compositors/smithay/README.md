# Manual-runtime client import compatibility

Baseline: Smithay 65aa86fa5236e41775c313408102a5d5c2d1e2ca.
The niri workspace uses the local smithay-driver-work checkout through its
Cargo patch section. Apply 0001-manual-nvidia-import-compatibility.patch at
that baseline to reproduce the dependency sources.

The isolated NVIDIA 620.70.06 runtime reproduced diagonal corruption in real
Intel-to-NVIDIA DMA-BUF imports. A 257x129 ABGR8888 Intel producer has correct
pixels and a 1028-byte linear pitch; destination rows shift one pixel per row.
A CPU-memory import control renders correctly on NVIDIA. With the compatibility
flag enabled, the same native test executable passes both linear and Intel
X-tiled producer cases. See validation/client-import-comparison.json and logs.

OPTIMUS_NVIDIA_INTEL_DMABUF_CPU_COPY=1 rejects Intel-exported (i915/xe fdinfo)
DMA-BUF texture imports on NVIDIA GL contexts. MultiRenderer imports on the
source GPU and copies through CPU memory instead. NVIDIA local composition,
scanout and native client-buffer imports remain enabled. This costs CPU copying
for foreign Intel buffers. Only the versioned manual runtime sets the flag.
The CPU fallback copies complete images because ImportMem::update_memory
requires a full-size source image, not packed partial-damage readbacks.

This is compatibility evidence on the experimental kernel/module stack, not
a claim of stock upstream driver reproduction. No upstream issue/PR has been
filed for this hardware failure. A successful offscreen pixel test does not
prove the laptop's live desktop, reverse switch or failure recovery.

Patch3 replaces the common foreign-buffer CPU path with GPU shadow conversion:
linear shared allocations have padded pitches while preserving the logical
image dimensions. NVIDIA rejects unsafe unaligned/tiled direct imports, then
MultiRenderer converts on the source GPU into the aligned linear allocation.
The destination acquire fence is queued before sharing a texture with raw GLES
effects. Native tests for linear and X-tiled Intel producers pass with
OPTIMUS_REQUIRE_GPU_TRANSFER=1, which rejects the CPU fallback entirely.
The test guard is not enabled in the installed runtime: unsupported cases can
still fall back, and timing logs expose CPU transfer attempts. Zero CPU transfers
across the actual desktop workload remains an acceptance check, not a claim
made solely from these two producer cases. The old compatibility environment
variable name is retained, but now selects aligned GPU transfer compatibility.
