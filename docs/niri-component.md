## Prebuilt niri component

This repository builds the pinned niri and Smithay patches in GitHub Actions.
Installation does not compile niri. No job builds a kernel, installs a driver,
changes a session or performs a physical GPU switch.

Supported binary target: Arch Linux x86-64. Other distributions require their
own ABI-compatible build recipes. The source recipe records upstream commits,
patch hashes and complete patched Git tree IDs. Cargo uses the supplied lockfile.

The build job runs workspace release tests, the software EGL context tests and
the handoff coordinator tests. It uploads the binary package, corresponding
source, installer, checksums, runtime dependencies and build package versions.
These checks do not establish hardware switching support. Patched driver modules
are still required. Bidirectional switching was tested on the documented Acer
profile; CI alone does not verify physical switching.

## Install a CI artifact

Download and extract the GitHub Actions artifact from a successful trusted run.
Verify the artifact's source/run identity before using its bundled installer.
Then verify the checksums and install the component:

```sh
sha256sum --check SHA256SUMS
python install-niri.py niri-26.04-optimus-alpha1.tar.gz
```

The installer creates a versioned component under
`~/.local/lib/optimus-niri/releases`. It preserves the distribution's niri
binary and does not log out, change the selected desktop session or restart
anything. `--activate` selects this component's `current` symlink only. The
Optimus session launcher must separately choose a compatible driver/module
stack before using it for live switching.

A failed build never replaces an installed component. Distribution updates
continue normally. The daily upstream check reports newer revisions; a new
recipe needs a clean patch application and passing CI before it is supported.
No public release or automatic activation is performed by this workflow.

## Build workflow

Push this repository to GitHub. The workflow runs for source/tool changes,
pull requests, manual dispatches and a daily schedule. Actions and the container
base are pinned. Arch userspace build dependencies update within that container;
the exact installed package versions are retained with each artifact.

`python components/compositors/niri/build.py prepare --work work` fetches and patches exact upstream
revisions. `build` runs tests and packages the binary. The build receipt binds
the binary hash to the source tree IDs. The installer checks every payload file
and installs through a temporary directory before selecting a version.

Source patches retain their upstream licensing. niri is GPL-3.0-or-later;
Smithay is MIT licensed. Their license texts are included beside the recipe,
and the corresponding source archive retains the original license files.
