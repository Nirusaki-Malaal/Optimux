# Display and rendering probes

`probe` creates a GLES context on the current Wayland display and verifies a
red pixel in an offscreen framebuffer. It reports the GL vendor, renderer and
EGL render node. It does not open a window or switch the panel.

```sh
cc -Wall -Wextra -Werror probe.c -o probe $(pkg-config --cflags --libs egl glesv2 wayland-client)
```

`drm-refresh /dev/dri/cardN` samples active CRTC sequences without changing modes.
`collect-timings.py` collects hardware samples and compositor timing logs.
`benchmark-session.py` animates the overview on the current GPU, restores the
previous overview state and checks that the route and windows were preserved.
It requires the instrumented niri runtime and the compiled `drm-refresh` probe.

Reported render times measure CPU/driver submission, not GPU execution. Frame
callbacks include idle and scheduling delays. Hardware refresh rate and content
frame rate are separate measurements. These tools do not measure optical input
latency. Compare identical animation workloads and exclude idle log windows.

See the [recorded benchmark](../../../docs/performance.md).
