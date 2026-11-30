# Implementation plan

## Component boundaries

The policy chooses a target GPU role. A compositor adapter owns session and
renderer integration. Driver modules own reservations and hardware operations.
Platform profiles identify firmware/panel pairings. The GUI uses the service API.
Noctalia remains an optional participant.

## Delivery order

1. Keep manual switching and bounded recovery reliable on the tested profile.
2. Verify frame pacing, copy counts and lifecycle behavior on the stock-module runtime.
3. Commission Auto with same-session physical reports, then test real workloads.
4. Finish clean-machine installation, update recipes and rollback acceptance.
5. Add kernel/hardware profiles, then additional compositor adapters.

Kernel images remain distribution-provided. Version-matched external modules
and prebuilt compositor packages carry the integration changes.

## Workflow

Implement connected paths in coherent batches. Reuse unchanged build outputs;
run affected checks when code changes or a previous check fails. Preserve source
revisions, reproducible commands and observed failures.

Upstream issues require reproduction against the relevant upstream code. Local
packaging and integration bugs are fixed locally. Component, VM and physical
hardware evidence are recorded separately.

The source archive preserves earlier design stages. [Current state](CURRENT_STATE.md)
records what is loaded and verified now.
