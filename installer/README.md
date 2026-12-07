# Terminal installer

The Python standard-library TUI installs checksummed release assets. It offers
the control application, policy and prebuilt niri. Kernel-module deployment is
not included. The running desktop and Auto setting remain unchanged.

```sh
python3 installer/cli.py --check
python3 installer/cli.py
python3 installer/cli.py --install control --no-desktop
```

The default prefix is `~/.local/lib/optimux`. Use `--prefix` to change it.
Arrow keys move, Space selects, I installs, R rolls control back and Q exits.
Control requires an existing runtime matching the running kernel. Binaries
currently target Arch Linux x86-64.

`catalog.json` binds each asset to a release tag and SHA-256 checksum. Update
both when publishing a release. Downloads use authenticated GitHub CLI when
available, then the GitHub API with `GH_TOKEN` or `GITHUB_TOKEN`, or public URLs.

See the [installation guide](../docs/installation.md) for bootstrap commands.

## Install the Git checkout

The default installer uses the published release catalog. Running `cli.py`
inside a clone does not select source mode automatically.

```sh
git clone https://github.com/Nirusaki-Malaal/Optimux.git
cd Optimux
python3 installer/cli.py --source --check
python3 installer/cli.py --source --install control
```

The curl bootstrap accepts the same option:

```sh
curl -fsSL https://raw.githubusercontent.com/Nirusaki-Malaal/Optimux/main/install.sh | sh -s -- --source --install control
```

`OPTIMUX_REF` selects a branch, tag or commit for the curl bootstrap. It resolves
that revision once and downloads the complete snapshot at that commit.

Source mode builds the GUI and X11 helper locally and installs the pinned NVML
Python bindings into a private build environment. It requires Rust/cargo, a C
compiler, pkg-config, Python venv/pip, libX11/libXres development files and GPUI's
Wayland, font, Vulkan and OpenSSL development libraries. Build failures include
the log path and do not fall back to an older release.

An existing compatible Optimux runtime is required. This command does not build
or replace the kernel, driver or compositor. Those components keep their own
build and compatibility checks.

Installed versions use `0.1.0-git.<revision>.<content-hash>`. Changing checkout
contents produces a separate release; reinstalling identical contents verifies
and activates the existing release. Build products are cached under the install
prefix. Run `optimux` from `<prefix>/control/current/bin` to use that installation.
