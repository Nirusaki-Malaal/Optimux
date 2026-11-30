# Control UI

The Rust/GPUI application displays the active GPU, panel mode, scale and policy
state. Switch requests go through the backend service; the UI does not call
firmware or driver ioctls directly.

```sh
optimus-control
optimus-control --status
```

Controls are disabled while a handoff is unsettled or the session is unsupported.
Manual selection pauses Auto. Closing the window leaves an active handoff under
the executor's control.

## Build

```sh
cargo build --locked --release --manifest-path components/control-ui/Cargo.toml
cargo test --locked --manifest-path components/control-ui/Cargo.toml
```

GPUI is pinned to 0.2.2 with the Wayland backend. The Cargo lockfile also retains
libc/mio versions compatible with GPUI's xattr dependency.

The policy service and compositor adapter are separate components. Their
entry points are supplied through `OPTIMUS_POLICY_SERVICE` and
`OPTIMUS_BACKEND_CLI` in an installed release.
