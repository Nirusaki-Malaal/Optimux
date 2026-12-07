# Terminal installer

Install the reviewed stack from the current checkout:

```sh
python3 installer/cli.py --source --install all
```

The installer detects niri or Plasma/KWin, builds its reviewed compositor,
installs external modules through DKMS, then configures the GUI and policy.
It does not rebuild the kernel or replace a running compositor. Save work and
reboot after module installation, then select the Optimux session at login.
Auto remains unchanged until you enable it.

Use `--check` or `--plan` to inspect compatibility without installing.
From a TTY, specify `--compositor niri` or `--compositor kwin`.
Source builds use Linux x86-64 host capabilities instead of a distro whitelist.
The installer uses available pacman, DNF or apt tooling for build dependencies,
and mkinitcpio or dracut for boot images. No separate Nobara package is needed.
The current external-module recipes cover Linux 7.3.6, NVIDIA
620.73.04/620.85.02 and the reviewed Acer PHN16-71 BIOS V1.20 profile.
KWin must match a reviewed 6.8.3 or 6.8.4 recipe. Unsupported combinations stop
before installation. Suspend/wake remains experimental.

```sh
curl -fsSL https://raw.githubusercontent.com/Nirusaki-Malaal/Optimux/main/install.sh | sh -s -- --source --install all
```

The bootstrap resolves `OPTIMUX_REF` (default `main`) once and downloads the full
snapshot at that commit. `--source` builds that checkout rather than selecting an
older release. Source mode is the default, including on machines with an existing runtime. `--release` selects checksummed assets
from `catalog.json`; the current release catalog supports niri only.

Arrow keys move, Space selects, I installs, C changes compositor, S changes
source/release mode and Q exits. R rolls back only the control component.
Build and install commands stream output line by line into a live log view.
PgUp/PgDn scroll, End follows new output, and L toggles the component menu.
The view keeps the latest 1,000 lines; complete output remains in the build log.
Plain terminal mode streams the same output.
Unknown terminals fall back to a plain menu. Privileged operations use sudo
on the terminal before background builds; passwords are not stored.

Disk space is checked on each build filesystem before compilation. Low space
stops with the cache path and required space. Local niri installation builds the
executable; workspace and EGL tests remain enabled in CI builds.

Missing build dependencies are installed through the detected package manager.
Matching NVIDIA open DKMS sources remain required. Existing akmods-only driver
providers are reported as a missing build capability, not silently replaced.
The Arch path can install matching nvidia-open-dkms from its repository.
DNF/apt KWin builds resolve development dependencies through native builddep
metadata; the builddep plugin and source repositories must be available.
RPM/DEB integration has filesystem and command-contract tests, not a completed
Nobara hardware install test. NVIDIA packages must match
the reviewed userspace version. Builds are cached under the install prefix,
which defaults to `~/.local/lib/optimux`. A failed build reports its log path and
does not fall back to a release. Source control versions include the revision
and content hash. Desktop/backend/runtime settings get separate immutable bundles.

DKMS failures restore captured boot images, module files and managed configuration.
Recovery copies remain under `/var/lib/optimux/recovery`. This file recovery does
not roll back the package manager database. Running graphics modules are not unloaded.
Staged and loaded module IDs must agree before switching is enabled.

See the [installation guide](../docs/installation.md) for session and power details.

The dracut path uses explicit kernel/image arguments and adds the matched drivers
and early modprobe configuration to that image. See the upstream
[dracut usage documentation](https://github.com/dracut-ng/dracut/blob/main/man/dracut.usage.adoc).
Firmware identity checks are independent of the distribution; recognizing the
board does not establish compatibility with a different BIOS revision.
