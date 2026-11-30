# Source layout

| Directory | Contents |
| --- | --- |
| `components/compositors/niri` | Pinned source recipe, cloud build and prebuilt installer |
| `components/platforms` | Hardware profiles and kernel allowlist generation |
| `components/policy` | Shared policy, sensors and compositor adapter modules |
| `components/control-ui` | GPUI application and Cargo lockfile |
| `components/kernel/handoff` | Coordinator, registry, Intel integration, component tests and stock-kernel port |
| `components/drivers/nvidia` | 35 driver patches, exact changed source overlays and provenance |
| `components/drivers/i915` | Exact modified stock-kernel i915 source overlays |
| `components/packaging` | Component archive builder, installer, update queue and desktop integration |
| `components/shells/noctalia` | Optional shell participant integration |
| `tools/boot` | Boot-image preparation and validation helpers, including historical experiments |
| `tools/performance` | Timing, overview and render-client probes |
| `tools/diagnostics/shutdown` | Shutdown evidence collection |
| `history` | Original compositor patch series and integration follow-ups |
| `tests/upstream` | Focused upstream allocation reproducer |
| `docs` | Installation, architecture, component contracts and benchmark results |

The import inventory maps every imported source file to its original integration
workspace path and checksum. `tools/assemble_workspace.py --output /new/path`
reconstructs that source layout without compiling or installing anything.
Upstream trees, generated binaries, local credentials, screenshots and firmware
dumps are excluded. Upstream trees must be fetched by their pinned recipes.

This is the current implementation source, including experimental and historical
tools. Some integration scripts still use local development paths. The portable
niri CI component has a separate build/install entry point. Uploading the sources
does not establish universal hardware support or a completed first release.

Check the main README and tool requirements before running legacy boot scripts. New stock-kernel
boot entries require the full initramfs audit and matching real root-disk VM proof.
