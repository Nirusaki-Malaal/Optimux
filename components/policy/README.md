# Switching policy

The session service samples workloads, applies app rules and requests a target
role through the compositor adapter. The GUI is optional.

```sh
optimux policy status
optimux policy mode manual
optimux policy mode auto
optimux policy observe
optimux policy rule steam_app_570
optimux policy rule steam_app_570 --remove
```

## Decision rules

- App leases use PID and process start time. PID reuse cannot inherit a lease.
- Automatic demand comes from detected games or explicitly selected app rules.
- Video playback, resolution, decoder activity and generic GPU utilization do not
  trigger promotion. Switching the panel cannot migrate an existing decoder.
- Explicit app rules require rendering evidence; an open render-node handle is insufficient.
- Missing telemetry remains unknown. It is not treated as an idle GPU.
- Shell, compositor and switch UI processes are excluded from demand.
- Qualification takes 2 seconds. Return delay is 15 seconds, minimum residence
  is 60 seconds and failure backoff is 120 seconds.
- Capture, session lock, external topology, lid state and executor health can
  inhibit a switch. Battery power blocks new promotions.

Manual requests pause Auto before execution. The executor serializes handoffs,
checks the current session and waits for the target route and shell readiness.
Repeated failures latch execution until reset.

## Configuration

| File | Contents |
| --- | --- |
| `~/.config/optimus-control/policy.json` | Mode and app rules |
| `~/.local/state/optimus-control/policy.log` | Decision history |
| `~/.local/state/optimus-control/automatic-switch.log` | Executor output |

Select Auto in the TUI, or explicitly enable it after checking the current
desktop:

```sh
optimux policy enable
```

This checks desktop readiness and records operator authorization for the current
boot, compositor PID, kernel and executable hash. A new session requires another
explicit enable. Recovery gates and workload inhibitors still apply. It does not
create hardware verification reports.

Operator-confirmed reports can separately commission both directions in the same
boot and compositor session:

```sh
optimux policy commission --reports /path/intel.json /path/nvidia.json
```

Commissioning binds to boot ID, compositor PID, kernel and executable hash.
`observe` disables live execution. `reset` clears a failure latch without bypassing
commissioning or current inhibitors.

## Tests

```sh
python3 -m unittest discover -s components/policy -p 'test_*.py'
```

Software tests do not establish physical image, input or sleep/wake correctness.

## KDE manual switching

The frontend selects the KWin adapter in KDE sessions and retains Niri as the
configured fallback for Niri sessions. Patched KWin supplies the current panel
owner and native-rendering state; KScreen supplies resolution, refresh and scale.
The alpha9 controller enables experimental manual GUI switching, with an
exclusive actor lock, fenced snapshot probe and bounded recovery attempts.
Software adoption resumes rendering without asserting physical visibility.
Automatic switching remains disabled pending manual handoff acceptance. The observation adapter never interprets missing workload
telemetry as idle demand and does not claim physical visibility.
