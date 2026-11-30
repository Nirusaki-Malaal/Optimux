# Component boundaries

Each implementation owns its source recipe, build entry point and installer.
Cross-component contracts are versioned separately from upstream releases.

| Path | Responsibility |
| --- | --- |
| `components/compositors/niri/` | Niri and Smithay patches, cloud build, binary package and installer |
| `tests/compositors/niri/` | Archive validation and component installation contracts |
| `.github/workflows/` | Build orchestration and artifact retention |
| `components/platforms/` | Shared hardware identity, endpoint pairing and generated kernel profiles |
| `assets/` | Optimux branding |
| `docs/` | Compatibility and installation documentation |

The policy, control UI, driver overlays, coordinator and packaging sources are
now included in their component folders. See [source-layout.md](source-layout.md)
for the complete inventory. Additional compositor adapters and platform profiles
remain future work; empty adapters are not advertised as supported.

Policy chooses a target role through an adapter contract. A compositor adapter
owns session discovery and renderer handoff. Driver modules own kernel-side
reservations and hardware operations. Platform profiles identify supported
panel pairings and firmware. The GUI calls the service rather than driver or
compositor commands directly. Optional desktop-shell integration is a separate
participant, never a policy dependency.

A component manifest records architecture, distribution ABI, upstream commits,
patched tree hashes, patch checksums and protocol requirements. A package build
receipt binds its binary to that source recipe. Hashes provide integrity, not
publisher authentication. CI artifacts are private development candidates,
not signed public releases.

The current CI builds only the niri component. It cannot establish kernel-module
compatibility, physical display correctness, frame pacing or recovery safety.
Those require separate hardware acceptance evidence.

Updates produce candidates. They never rewrite `/usr/bin/niri`, restart a
session, activate driver modules or block a distribution package transaction.
An unsupported upstream revision is reported for maintenance. A validated
candidate can be selected for a future session while retaining the stock
compositor and previous component.
