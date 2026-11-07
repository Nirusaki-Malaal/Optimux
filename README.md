# Optimux

<p align="center"><img src="assets/optimux-3d.png" width="160" alt="Optimux penguin logo"></p>

Modular GPU switching for Linux.

The repository includes policy, GUI, kernel/driver integration, packaging and validation sources. Patched niri and Smithay are built through automated CI.
Users install a prebuilt compositor instead of compiling it locally. No job
builds or replaces the kernel.

This is an experimental component repository. A manual stock-kernel round trip has been observed on one Acer PHN16-71. Broader hardware, lifecycle and performance acceptance remains incomplete. Installing niri alone does not enable Advanced Optimus.

- [Source layout](docs/source-layout.md)
- [Development history](docs/history.md)
- [Component contracts](docs/architecture.md)
- [Niri builds and installation](docs/niri-component.md)
- [Pinned recipe](components/compositors/niri/recipe/manifest.json)

The penguin is an Optimux mark using a green GPU motif. It is
not an NVIDIA logo or an endorsement by NVIDIA.
