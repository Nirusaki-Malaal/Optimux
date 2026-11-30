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
