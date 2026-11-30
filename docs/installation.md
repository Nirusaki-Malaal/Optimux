# Installation

The terminal installer downloads prebuilt userspace components. It does not
compile a kernel, switch GPUs or restart the session.

## Start the TUI

For a public checkout:

```sh
curl -fsSL https://raw.githubusercontent.com/Nirusaki-Malaal/Optimux/main/install.sh | sh
```

The repository is currently private. With GitHub CLI authentication:

```sh
gh api -H 'Accept: application/vnd.github.raw+json' \
  repos/Nirusaki-Malaal/Optimux/contents/install.sh | sh
```

For curl with an existing token in `GH_TOKEN`:

```sh
curl -fsSL -H "Authorization: Bearer $GH_TOKEN" \
  -H 'Accept: application/vnd.github.raw+json' \
  https://api.github.com/repos/Nirusaki-Malaal/Optimux/contents/install.sh | sh
```

Use arrow keys to navigate, Space to select and I to install. The confirmation
screen shows the selected components. R selects a verified previous control
release when one is available.

## Available components

| Component | Requirement |
| --- | --- |
| GUI + policy | Arch x86-64 and an existing compatible runtime |
| Prebuilt niri | Arch x86-64 and matching system libraries |
| Kernel modules | Existing runtime is retained; generic deployment is pending |

The default prefix is `~/.local/lib/optimux`. Downloads are checksummed against
the release catalog. Niri installation preserves the distribution binary and
running session. Installing the GUI does not enable Auto. Launch Optimux from the desktop menu
or with `~/.local/lib/optimux/control/current/bin/optimus-control`.

The niri component is staged for a future session. Installing it alone does not
configure a new Optimux display session or provide matching kernel modules.

```sh
python3 installer/cli.py --check
python3 installer/cli.py --plan
python3 installer/cli.py --prefix /custom/path
```

The supported hardware profile remains Acer PHN16-71 BIOS V1.20. Other machines
need validated platform and module packages before live panel switching.
