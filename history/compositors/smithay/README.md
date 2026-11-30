# Smithay compatibility patches

Base commit: `65aa86fa5236e41775c313408102a5d5c2d1e2ca`.

The five patches handle Intel-exported buffer imports on the NVIDIA manual
runtime, share current client textures with GLES effects, align GPU shadow
transfers, cache driver identity and refresh shadow contents.

Apply the patches in numeric order. The source manifest records the resulting
files and patch hashes. The current compositor CI recipe includes the equivalent
combined change.

GPU transfers and CPU fallback attempts are counted separately. Renderer-local
composition does not establish which GPU an existing application uses. Benchmarks
record the observed route, renderer, transfer counters and workload.
