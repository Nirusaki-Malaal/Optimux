# Automatic panel policy

This is the first session policy implementation for Optimus Control. **Auto is
now enabled for the current commissioned session after real video hardware
validation with the loaded phase-admission fix.** A 4K NVIDIA workload promoted
the panel and returned Intel after a deliberate manual override/resume test.
A second uninterrupted Intel-decoded video cycle passed without mpv metadata.
The earlier failed hardware cycle remains preserved. Real game validation is
still in progress; unattended reliability across arbitrary apps is not claimed.
The UI explicitly labels that distinction. Selecting Manual pauses candidates;
selecting an Intel/NVIDIA card also selects Manual before the existing handoff.
Application rules can be added/removed using the UI's running-app list.

Implemented:

- A session-local service independent of the GPUI window, persisted mode/rules,
  private same-user Unix IPC, and a niri startup entry.
- Application process leases keyed by PID/start time; Alt-Tab and window
  minimization do not drop a previously admitted lease. PID reuse cannot inherit it.
- Qualified visible external applications need NVIDIA graphics engine evidence.
  Open DRM handles alone are not enough. Missing telemetry is unknown, not idle.
  Per-client counter observations are deduplicated by PCI/client/engine identity.
- Shell, compositor and switch UI are excluded from demand. The default rule is
  `steam_app_*`, not Steam itself or every Wine process. Other IDs are opt-in.
- 2-second qualification, 15-second return delay, 60-second minimum residence,
  sampling-gap invalidation, 120-second failure backoff and repeated-failure latch.
- AC state, active external topology, lid, session/lock state, niri capture events
  and coordinator health inhibit policy decisions as appropriate. Capture
  disconnection is unknown. Battery blocks new promotions without forcing a
  running game back to Intel. Compositor exit ends the observer service.
- A guarded executor wired behind commissioning, using the same switch helper.
  It re-reads admission, preserves panel mode/scale, waits for exact route and
  native shell/IPC readiness, and never kills a hardware operation on UI close.
  A pending shell pidfd relaunch is not mistaken for readiness.
- A nonblocking shared helper lock rejects concurrent CLI/GUI transactions.
  GUI manual requests pause Auto; externally observed stable route changes also
  pause Auto. Manual work waits while the automatic executor is still settling.

## Commands

Run as the desktop user, without sudo:

```sh
optimus-policy status
optimus-policy mode auto
optimus-policy mode manual
optimus-policy rule steam_app_570
optimus-policy rule steam_app_570 --remove
optimus-policy observe
```

Config: `~/.config/optimus-control/policy.json`.
Decision history: `~/.local/state/optimus-control/policy.log` (rotated).
Execution output: `~/.local/state/optimus-control/automatic-switch.log`.
The service is discovered from the current authenticated niri process. It obtains
logind session identity from that compositor, so starting the CLI from an app
without XDG_SESSION_ID does not attach to the wrong login session.

## Commissioning the executor

Live execution requires two real operator-confirmed reports, one per direction,
from this same boot/compositor/kernel. `switch-test --verify-visible` is the
optional validation workflow that records actual visible-frame and live-input
confirmation. Software-only automatic acknowledgements do not qualify.

After those reports exist:

```sh
optimus-policy commission --reports /absolute/intel-report.json /absolute/nvidia-report.json
```

Commissioning binds to boot ID, compositor PID, kernel and compositor executable
hash. Until then, `execution_enabled` remains false and Auto only recommends.
Use `observe` to disable live execution again. `reset` clears a failure latch;
it does not waive commissioning or current inhibitors. Do not enable live work
while an unresolved hardware/lifecycle issue is present. The current session is
commissioned after real manual and automatic video-route validation. New sessions
remain gated until commissioned.

## Tests and limits

```sh
python3 -m unittest discover -s policy -p 'test_*.py'
```

Tests cover decisions, timers, multiple demands, battery, unknown telemetry,
manual override, backoff, generation invalidation and commissioning rejection.
They do not simulate away physical handoff requirements. The live IPC, rule
persistence, capture observation, actual session discovery, shell readiness and
real helper lock contention are checked separately during installation.

Remaining work before broader rollout: managed game launches and robust
Steam/Proton descendant/cgroup leases, live NVIDIA telemetry availability across
applications and full logout/suspend/topology stress. Automatic video hardware
cycles have passed. External app leases follow validated PID/start identities,
including XRes-resolved X11 clients and observed GPU descendants; this is not a
complete launcher/cgroup tracker. Other applications may keep NVIDIA awake
when its panel is on Intel; this service does not force GPU power-off or silently
change refresh/scaling. New boots/logins require commissioning again in this
initial experimental rollout. Fresh NVIDIA reverse bootstrap remains blocked.

## General media detection and actual validation

The read-only NVML probe uses matching NVIDIA runtime libraries and official
nvidia-ml-py 13.615.71 bindings isolated in
the bundled vendor directory (or the development cache). It skips a GPU whose runtime
status is not active. GPU process identities and descendants are checked against
PID/start time. Shell/compositor/Steam launcher processes are excluded.

Steam game identities, active 4K mpv dimensions, Intel DRM video-engine deltas,
NVIDIA decoder activity and sustained NVIDIA SM pressure can qualify visible
workloads. Independent game/media evidence does not need an NVIDIA context.
Video-engine activity is a conservative media trigger, not proof of 4K resolution;
encoding or lower-resolution playback can promote too. Inherited application
GPU/decoder devices are not migrated by this panel policy. Firefox, Haruna and
VLC depend on actual telemetry availability, not title or filename guessing.

The installed mpv script reports only process identity, dimensions, playback
state and decoder, with no filenames or URLs. PID reuse, stale reports and
malformed dimensions are rejected. Media activity expires after eight seconds;
game leases follow observed live members. Unknown telemetry retains dependent
leases rather than declaring them idle.

49 regression tests and the real 790-request isolated service soak passed.
Actual synthetic 4K playback/detection passed on Intel VA-API, NVIDIA direct NVDEC
and the general Intel engine path without metadata. These are not Auto cycle
passes. validation/policy-live-cycle.json records the failed physical Auto test.
Fresh operator confirmation after rendering resumes can be recorded with
confirm_report.py; its current-transaction/native-shell checks must pass and
an actual user image/input answer is required. The frozen image is not claimed
visually verified by that workflow.

Latest hardware evidence is in validation/auto-phase-fix-cycle and
validation/auto-intel-media-cycle. Both native composition routes, existing
compositor identity, 165.002 Hz, scale 1.25 and shell readiness were checked.
The operator confirmed visible image and input for the first cycle. Manual
application GPU/decoder choice is retained across panel moves. Fresh login or
boot invalidates this experimental commission rather than silently actuating.

## X11 application provenance

Niri IPC can report xwayland-satellite as the PID of an X11 game surface. The
policy resolves that transport PID using XRes 1.2 local-client identities, matches
both actual WM_CLASS and title, and verifies same-user process start time. It
does not trust _NET_WM_PID or qualify a game using the proxy's GPU context.
Ambiguous clients, stale/reused PIDs and unavailable probes remain unknown.
Native Wayland windows are unchanged. The read-only helper is built from
policy/x11_probe.c, links libX11/libXRes, and is installed as
~/.local/lib/optimus-control/x11-probe. It runs only when X11 proxy surfaces exist.

The real Farmington Tales window reproduced the issue: niri PID 6727 was the
proxy, while XRes identified game PID 67913 and NVML independently confirmed its
NVIDIA graphics context. The before/after evidence is in validation/farmington-*
and validation/auto-farmington-game-attempt2/xwayland-provenance-before.json.
57 regression tests and a 791-request isolated service soak pass with this path.
These component results do not substitute for the separate game hardware cycle.
