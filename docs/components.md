# Installable components

| Component | Responsibility |
| --- | --- |
| Policy core | Workload qualification, leases, app rules and backoff |
| Session service | Observations, user configuration, IPC and request coordination |
| Compositor adapter | Session identity, presentation readiness and renderer handoff |
| Driver endpoints | Resource reservations, panel routing and recovery |
| Platform profile | Panel pairing and firmware compatibility |
| Control application | Manual/Auto controls and application settings |
| Shell integration | Optional shell-renderer refresh |

The current compositor adapter targets niri. KWin and Mutter are planned.
The tested platform is Acer Predator PHN16-71 BIOS V1.20.

Policy requests a target through the adapter. The adapter revalidates session
identity and admission before executing a handoff. A successful response records
the observed route and presentation state. Physical image/input acceptance is
recorded separately. Existing application GPU contexts are not migrated by a
panel ownership change.

Installation selects verified, versioned component sets. The previous release
remains available for rollback. Updates stage candidates without replacing the
distribution compositor, restarting a session or unloading active display drivers.
Unknown kernel, driver and compositor combinations require a matching recipe.

The terminal installer currently packages userspace components and requires an
existing compatible runtime for control installation. Generic module deployment
and additional platform profiles remain pending.
