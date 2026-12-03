# Source layout

| Directory | Contents |
| --- | --- |
| `components/compositors/niri` | Pinned source recipe, cloud build and prebuilt installer |
| `components/platforms` | Hardware profiles and kernel allowlist generation |
| `components/policy` | Shared policy, sensors and compositor adapter modules |
| `components/control-ui` | GPUI application and Cargo lockfile |
| `components/kernel/handoff` | Coordinator, external registry, module tools and tests |
| `components/drivers/nvidia` | 35 driver patches, exact changed source overlays and provenance |
| `components/drivers/i915` | Pinned stock-kernel i915 overlay and preparation tool |
| `components/packaging` | Component archive builder, installer, update queue and desktop integration |
| `components/shells/noctalia` | Optional shell participant integration |
| `tools/boot` | Active session template and switch helper |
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

The old full-kernel patch/build experiments have been removed. Current module
staging and boot-image validation are under `components/kernel/handoff/stock-kernel`.
The installed kernel image stays unchanged. Hardware acceptance remains separate
from module builds and VM tests.
