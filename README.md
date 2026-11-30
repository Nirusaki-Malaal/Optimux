# Optimux

<p align="center"><img src="assets/optimux.svg" width="160" alt="Optimux penguin logo"></p>

Modular GPU switching for Linux.

The first component packages patched niri and Smithay through automated CI.
Users install a prebuilt compositor instead of compiling it locally. No job
builds or replaces the kernel.

This is an experimental component repository. Stock-kernel physical switching
is not yet validated. Installing niri alone does not enable Advanced Optimus.

- [Component layout](docs/architecture.md)
- [Niri builds and installation](docs/niri-component.md)
- [Pinned recipe](components/compositors/niri/recipe/manifest.json)

The SVG penguin is an original Optimux mark using a green GPU motif. It is
not an NVIDIA logo or an endorsement by NVIDIA.
