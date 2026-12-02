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

## Transition tracking

`optimux/transition.h` adds a compositor-independent transaction tracker over the
same transport. Use it from one thread at a time. Zero-initialize its state,
call `optimux_transition_begin`, then poll without repeating submission. An ADOPT result supplies the exact kernel
ticket. After adopting its retained framebuffer and logical output, pass that
ticket to `optimux_transition_adopted`. Visibility confirmation is a separate
explicit call to `optimux_transition_confirm`; polling never acknowledges a
visible image. Rejection permits a new restored-source ticket to be adopted.

Keep both scanouts and the ordinary-commit exclusion until SETTLED. A HELD
result, missing authority or failed status query requires recovery while retaining
those resources. The tracker validates transaction identity and generation and
rejects stale tickets. It does not implement rendering, session lifecycle or a
physical visibility probe. The KWin controller still needs to connect it.
