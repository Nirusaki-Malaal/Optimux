# KWin bridge

Experimental patch for [KWin 6.8.4](https://invent.kde.org/plasma/kwin/-/tree/v6.8.4),
pinned by commit and tree hash in `recipe/manifest.json`. It is disabled by default.
The bridge links the shared `components/handoff-client` library and exposes discovery
through `org.kde.KWin`, `/org/optimux/Handoff`, `org.optimux.Handoff1.status`.

Discovery reports the compositor's actual DRM masters, atomic support, internal
outputs, rendering device and coordinator access. It does not bind the coordinator,
change the route, or enable Auto. Policy, telemetry and GUI remain separate components.
The current library/kernel ABI supports an Intel/NVIDIA pair.

Native switching is not enabled. The patch now includes logical-output rebinding
that preserves the output name, UUID and geometry, plus commit-queue admission gates.
The patch also includes per-GPU CRTC/retained-framebuffer adoption helpers and a
renderer replacement helper with rollback. The D-Bus `preflight` method inhibits rendering for at most one second while
existing commits drain through the event loop. It then acquires both commit queues,
checks internal connectors, compatible CRTCs, the source framebuffer, panel identity
and leases, and releases every queue. Rendering resumes on success or timeout.
It does not bind or change the MUX route. Atomic scanout frames are read from the
primary plane, including after software adoption, rather than the legacy CRTC
framebuffer slot.

`probeScanout` additionally tests one temporary GPU-only target snapshot without
binding or switching. The target allocation uses the scanout GPU's allocator,
KWin's existing `MultiGpuSwapchain`, modifier negotiation and explicit
completion fences. Its upstream Vulkan/EGL paths handle copy and stride details.
Intel-to-NVIDIA handoff snapshots use an EGL GPU copy through a linear bridge
into target-local scanout memory. The source GPU decodes its own tiling/compression.
NVIDIA-to-Intel snapshots use the existing Vulkan GPU transfer implementation with
host memory imported by both GPUs. This handles NVIDIA exposing linear buffers as
external-only EGL images; it never imports NVIDIA-local DMA-BUFs into Intel.
Both paths keep CPU code out of pixel transfer. The host allocation is ordinary RAM,
not zero-copy VRAM sharing. These copies occur only for retained handoff snapshots.
The unsafe Intel-compressed-to-NVIDIA Vulkan path stays excluded. A lost/reset render
device blocks admission until a fresh working session exists. Unsupported formats,
fences or host-import capabilities reject preparation before MUX submission.
Snapshot targets must also support EGL framebuffer attachment for privacy clearing;
Intel targets prefer LINEAR modifiers. External-only textures are rejected before
attachment. `probeRoundtrip` checks Intel → NVIDIA → Intel offscreen copies, fence
completion and framebuffer usability without binding or switching the MUX. The
manual actor requires this check before its first submission in an unbound session.
An offscreen pass does not prove physical scanout or native renderer adoption. The probe releases its
temporary target before returning; framebuffer IDs are not reusable handles.

The controller validates topology before capture and acquires the queues only after
a composed frame is retained and its render loop is inhibited. A busy queue at
request time cannot reject capture before that drain phase.

The experimental controller now connects composed-frame capture, both retained
scanouts, BIND/SUBMIT, exact presentation tickets, logical-output adoption and
renderer replacement. Commit queues and render loops stay excluded until kernel
settlement. It then waits for a live native frame before reporting idle. A rejected
adoption or negative operator confirmation asks the kernel to restore the source;
the restored-source ticket goes through the same adoption path.

Switching remains disabled by default outside the experimental session. The
manual frontend requires controller API 2 and serializes switch requests. Its
software-adoption acknowledgement releases rendering without claiming physical
visibility or input verification. Automatic policy remains inhibited. Retained snapshots now support GPU privacy blanking. Session pause marks bound
endpoints for reauthorization, with bounded resume retries and a sleep inhibitor
during handoff. Software adoption uses a separate coordinator capability and
does not claim physical visibility. These paths still need hardware tests.
Safe teardown and recovery after a first-live-frame timeout remain incomplete.
The policy/UI observation adapter reports the current route and display metrics.
Alpha14 exposes manual GUI actuation in the experimental session. Physical
handoff acceptance is still pending; automatic switching remains disabled.

The same patch also applies to the reviewed v6.8.3 base. Clone that tag and
pass `--tag v6.8.3` to `prepare.py` when matching a Plasma 6.8.3 installation.
The builder checks each base commit against its own expected patched tree.

Prepare the patch:

```sh
git clone --depth 1 --branch v6.8.4 https://invent.kde.org/plasma/kwin.git kwin-source
python components/compositors/kwin/prepare.py --source kwin-source --output kwin-optimux
cmake -S kwin-optimux -B build/kwin \
  -DKWIN_BUILD_OPTIMUX_HANDOFF=ON \
  -DOPTIMUX_HANDOFF_CLIENT_SOURCE_DIR="$PWD/components/handoff-client"
```

The last command needs KWin's KDE Frameworks, Qt and graphics development dependencies.
Do not replace a working compositor with this experimental candidate.

The isolated SDK keeps KDE build dependencies off the running desktop:

```sh
python components/compositors/kwin/build.py sdk
python components/compositors/kwin/build.py configure --source kwin-optimux --build /tmp/optimux-kwin-build
python components/compositors/kwin/build.py build --source kwin-optimux --build /tmp/optimux-kwin-build
python components/compositors/kwin/build.py test --source kwin-optimux --build /tmp/optimux-kwin-build
```

The container has no desktop sockets, DRM devices or network during compilation/tests.
The logical-output tests exercise KWin's real class with presentation doubled.
They cover 100 backend changes, repeated rebinding to the same backend, signal
connections and identity preservation when scale changes. Native snapshot
allocation and cross-GPU import still require hardware validation. These tests
do not prove physical switching or runtime commit-queue admission. The controller
tests run its real default opt-out and missing-device/session paths with a Noop
session and no DRM devices; they do not simulate a successful hardware handoff. Workload qualification
and process evidence live in the shared policy core rather than the KWin adapter.
Output rebinding stores the adopted layout before connector rediscovery, preventing
an old per-connector profile from replacing the source scale or mode. A store/replay
regression test covers replacing a stale 100% endpoint preference with 125%.

## Local experimental session

`install.py` installs a complete staged KWin runtime under a new version in
`/opt/optimux/compositors/kwin/` and adds **Plasma (Optimux Test)** to SDDM.
It verifies private-library loading and retains the distribution's Plasma entry.
The launcher selects the private runtime through a user-runtime systemd override
and removes that override on session exit. It refuses to replace an active KWin.

The test session enables the manual test interface. It does not enable automatic
switching or verify physical presentation. Return to Intel before leaving an
experimental handoff session while teardown recovery remains incomplete.
The coordinator must advertise software-adoption support. The frontend queries
the loaded ABI before advertising manual readiness. Module updates must also be
included in the selected initramfs so a reboot cannot restore an older coordinator.
