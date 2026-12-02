# KWin bridge

Initial patch for [KWin 6.8.4](https://invent.kde.org/plasma/kwin/-/tree/v6.8.4),
pinned by commit and tree hash in `recipe/manifest.json`. It is disabled by default.
The bridge links the shared `components/handoff-client` library and exposes discovery
through `org.kde.KWin`, `/org/optimux/Handoff`, `org.optimux.Handoff1.status`.

Discovery reports the compositor's actual DRM masters, atomic support, internal
outputs, rendering device and coordinator access. It does not bind the coordinator,
change the route, or enable Auto. Policy, telemetry and GUI remain separate components.
The current library/kernel ABI supports an Intel/NVIDIA pair.

Native switching is not enabled. The patch now includes logical-output rebinding
that preserves the output name, UUID and geometry, plus commit-queue admission gates.
The controller still needs to prepare both scanouts, bind the coordinator, adopt its
presentation tickets and handle recovery/resume before KWin becomes selectable.
`available_targets` stays empty until that complete path is verified.

Prepare the patch:

```sh
git clone --depth 1 --branch v6.8.4 https://invent.kde.org/plasma/kwin.git kwin-source
python components/compositors/kwin/prepare.py --source kwin-source --output kwin-optimux
cmake -S kwin-optimux -B build/kwin \
  -DKWIN_BUILD_OPTIMUX_HANDOFF=ON \
  -DOPTIMUX_HANDOFF_CLIENT_SOURCE_DIR="$PWD/components/handoff-client"
```

The last command needs KWin's KDE Frameworks, Qt and graphics development dependencies.
Do not replace a working compositor with this discovery-only candidate.

The isolated SDK keeps KDE build dependencies off the running desktop:

```sh
python components/compositors/kwin/build.py sdk
python components/compositors/kwin/build.py configure --source kwin-optimux --build /tmp/optimux-kwin-build
python components/compositors/kwin/build.py build --source kwin-optimux --build /tmp/optimux-kwin-build
python components/compositors/kwin/build.py test --source kwin-optimux --build /tmp/optimux-kwin-build
```

The container has no desktop sockets, DRM devices or network during compilation/tests.
The logical-output test exercises KWin's real class with presentation doubled; its
100 backend changes do not prove physical panel switching. Workload qualification
and process evidence live in the shared policy core rather than the KWin adapter.
