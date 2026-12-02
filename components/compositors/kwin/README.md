# KWin bridge

Initial patch for [KWin 6.8.4](https://invent.kde.org/plasma/kwin/-/tree/v6.8.4),
pinned by commit and tree hash in `recipe/manifest.json`. It is disabled by default.
The bridge links the shared `components/handoff-client` library and exposes discovery
through `org.kde.KWin`, `/org/optimux/Handoff`, `org.optimux.Handoff1.status`.

Discovery reports the compositor's actual DRM masters, atomic support, internal
outputs, rendering device and coordinator access. It does not bind the coordinator,
change the route, or enable Auto. Policy, telemetry and GUI remain separate components.
The current library/kernel ABI supports an Intel/NVIDIA pair.

Native switching is not implemented. KWin's logical output has a fixed backend
output, while the panel must move between two DRM outputs without losing its identity.
Native adoption, commit queue quiescence, recovery and resume integration must land
before registering KWin as a selectable policy adapter. `available_targets` stays empty.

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
