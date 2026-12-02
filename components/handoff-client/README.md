# Handoff client

C ABI transport for compositor backends. It builds against the coordinator's
canonical header in `components/kernel/handoff/core`, owns its control descriptor,
and borrows the compositor's original DRM master descriptors. KWin links it through
`Optimux::HandoffClient`. Other native compositors can use the same library or its C ABI.

This component handles binding, submission, observation, acknowledgement, resume
reauthorization and unbinding. Rendering, buffer ownership, native output adoption
and physical image verification belong to the compositor. It never infers visibility,
retries an interrupted submission, or changes the firmware route by itself.

The current kernel ABI supports an Intel/NVIDIA pair. The existing niri backend
still has its Rust transport; moving that validated path to FFI is a separate migration.

Build and run the transport tests:

```sh
cmake -S components/handoff-client -B build/handoff-client -DOPTIMUX_HANDOFF_BUILD_TESTS=ON
cmake --build build/handoff-client
ctest --test-dir build/handoff-client --output-on-failure
```

Tests double ioctl responses and use real file descriptors. They do not test physical switching.
