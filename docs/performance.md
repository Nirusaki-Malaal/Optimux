# Performance

The current-GPU benchmark ran on 30 November 2026, using the stock Arch
7.3.6 kernel and the Optimux niri build on Intel. The internal panel was set to
1920 × 1200, 165.002 Hz and scale 1.25. The test did not switch GPUs.

After warm-up, the probe toggled overview 32 times. Four complete timing windows
covered 8.02 seconds of animation. The original overview state, windows and
panel route were retained.

| Measurement | Result |
| --- | ---: |
| Sampled hardware refresh | 164.634 Hz |
| Worst-window frame interval p95 | 12.148 ms |
| Worst-window render-submit p95 | 2.130 ms |
| Worst-window composition p95 | 1.552 ms |
| Worst-window queue p95 | 0.198 ms |
| CPU transfer attempts | 0 |
| GPU shadow copies | 0 |
| Skipped refresh periods | 119 of 1,320, about 9.0% |

Rendering fits inside the 6.06 ms refresh budget, but presentation still skips
refresh periods. This result does not establish constant 165 FPS. There is no
unmodified-compositor comparison or NVIDIA measurement in this run.

Render-submit time is a CPU/driver measurement, not a GPU timer query. The p95
values are the worst per-window values, not pooled percentiles. These results
do not measure input-to-photon latency.

The collector is in `tools/performance/native-client-probe/benchmark-session.py`.
It uses an instrumented compositor, the live IPC socket and a compiled
`drm-refresh` helper. Raw reports remain in the local validation directory.

## NVIDIA overview and native shell launch

The 29 November 2026 run used the earlier experimental runtime, before the
stock-kernel module port. The route stayed on NVIDIA. Composition and scanout
used the same GPU. The workload alternated overview 32 times with 0.15-second
dwell, retaining the initial overview state and windows.

Noctalia was relaunched through the compositor's native NVIDIA spawn defaults;
its observed render node changed from `renderD128` to `renderD129`.

| Measurement | Before | After |
| --- | ---: | ---: |
| Completion FPS, including dwell | 113.943–120.945 | 146.571–156.040 |
| Render-submit p95, ms | 3.773–3.842 | 3.239–3.456 |
| Frame preparation p95, ms | 0.914–0.935 | 0.559–0.592 |
| GPU shadow copies per timing window | 369–374 | 121–146 |
| Skipped refresh periods per timing window | 88–103 | 18–37 |
| CPU transfer attempts | 0 | 0 |

The hardware sequence sample after the change measured 165.018 Hz. The table
shows per-window ranges. The callback FPS includes dwell and scheduling; it is
not a maximum-throughput benchmark. GPU shadow copies remained nonzero.
Physical input-to-screen latency and constant 165 FPS were not established.

The two NVIDIA runs share a boot and compositor. They differ from the current
Intel benchmark in runtime, date and dwell, so the tables cannot establish a
relative GPU speedup.

The [result record](benchmarks/nvidia-overview-2026-11-29.json) retains the original
comparison values, report names and SHA-256 hashes. Raw reports remain in the
local validation directory. A matching NVIDIA run on the stock-kernel runtime
is still pending.
