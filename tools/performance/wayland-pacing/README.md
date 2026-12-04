# Wayland frame pacing probe

A 720×450 animated EGL window records `wp_presentation` timestamps, refresh periods,
feedback flags and client submit times. Frame callbacks throttle rendering. Run it
on each GPU with a new client process, then compare the reported GL renderer.

Generate client headers and private protocol code for the system's stable
`xdg-shell.xml` and `presentation-time.xml` using `wayland-scanner`. Compile
`probe.c` with those sources and `pkg-config --cflags --libs wayland-client
wayland-egl egl glesv2`. The generated headers must be named
`xdg-shell-client-protocol.h` and `presentation-time-client-protocol.h`.

Run the resulting binary inside the target Wayland session:

```sh
./pacing-probe 12 > capture.jsonl
python3 analyze.py capture.jsonl --warmup 2
```

The analyzer excludes the first two seconds. It reports delivered-frame cadence,
long presentation intervals and submit-to-present delay. Results include client
scheduling and compositor work. They do not establish input latency, pixel fidelity,
GPU execution time or overhead relative to a native-boot baseline. Keep the window
visible; closing or covering it can shorten or throttle the sample.
