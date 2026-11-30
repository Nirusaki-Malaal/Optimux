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
