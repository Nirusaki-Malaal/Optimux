# Optimus Control

Native Rust / GPUI panel controls for this PHN16-71 manual-switch stack.
Charcoal surfaces, lime accents, live display status and an activity drawer.

## Run

Open **Optimus Control** from the application launcher, or run:

```sh
/home/nirusaki/.local/bin/optimus-control
```

The launcher discovers the current user's niri socket and starts the app through
niri, inheriting the current GPU environment and matching driver libraries.
GPU card clicks request manual switches. The Auto toggle controls the session
policy service; the initial rollout observes decisions without actuating. Live
automatic execution requires explicit same-session commissioning. Opening the
app and `--status` do not initiate a hardware switch. Switches call `/opt/optimus-manual/bin/switch-test` directly, without
a shell or sudo. An unfinished/held transaction disables switching. A fresh
NVIDIA login currently cannot bootstrap the reverse handoff, so that state
shows an explanation instead of offering an unsupported action.

The app reports actual niri output, refresh and scale, plus composition and
scanout locality. Native display composition does not imply every existing
application uses the same GPU. Software completion is not proof of physical
image quality. A panel blank/freeze remains possible during a switch.

Switch work and status polling run outside the UI thread. The activity buffer
is bounded, and unchanged status does not request another redraw. Closing the
window does not cancel an in-flight hardware transaction. The switch helper
owns Noctalia GPU migration and desktop-widget panel binding.

## Build and check

```sh
CARGO_TARGET_DIR=/home/nirusaki/.cache/optimus-research/gpui-switch \
  cargo build --locked --manifest-path /mnt/files/optimus-research/gpu-switch-ui/Cargo.toml -j4
CARGO_TARGET_DIR=/home/nirusaki/.cache/optimus-research/gpui-switch \
  cargo test --locked --manifest-path /mnt/files/optimus-research/gpu-switch-ui/Cargo.toml -j4
```

The target directory is on the root filesystem because `/mnt/files` is almost
full. GPUI is pinned to 0.2.2, the released crate, using its Wayland backend.
That release transitively uses xattr 0.2.3. Compatible libc/mio versions are
pinned because the latest libc removed the ENOATTR alias used by that old crate.
This avoids editing the shared Cargo registry or maintaining a patched crate.

GPUI references: [official site](https://gpui.rs/),
[0.2.2 API](https://docs.rs/gpui/0.2.2/gpui/).

## Auto mode

The Manual/Auto selector, decision reason/countdown and application rule picker
are wired to the session service in [policy](../policy/README.md). Observe mode
is explicitly labeled. The service persists after this window closes and starts
with niri at subsequent logins. Profiles are opt-in, with a Steam game ID pattern
as the initial rule. Current hardware execution remains uncommissioned.

Use `/home/nirusaki/.local/bin/optimus-policy status` for the complete decision
and inhibitor report. Live mode, once commissioned, revalidates the same manual
helper and waits for native shell readiness. Manual selection supersedes
unsubmitted policy candidates. Closing this window never kills a transaction.
