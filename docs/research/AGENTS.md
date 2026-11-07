# Advanced Optimus project instructions

- Work in `/mnt/files/optimus-research` for this implementation.
- Do not use em dashes in messages or project documentation.
- Do not include `codex` in Git branch names. Use descriptive branch names and
  honor any specific branch name requested by the user.

## Upstream bugs

When an upstream bug is found:

1. Confirm the affected code belongs to upstream and record the exact upstream
   repository and revision. Check for an existing issue or fix.
2. Reproduce the bug against the actual upstream code and its relevant runtime
   path. Preserve the reproducer, commands, environment, logs and observed
   failure. A mock, rewritten implementation, simulated failure or fabricated
   result is not a substitute for a real upstream reproduction. Clearly
   identify any test doubles and the limits of source-extraction tests.
3. After a real reproduction, raise an upstream issue with the exact evidence
   and reproduction steps, or add the evidence to an existing matching issue.
4. Implement and validate a focused fix, then open an upstream pull request
   containing the fix, reproducer/regression test and validation results. Link
   the issue and accurately describe what was reproduced and tested.

The user has explicitly authorized opening these upstream issues and pull
requests. Do not repeatedly ask for permission for that workflow. If a bug
cannot be reproduced, record it as unconfirmed and continue investigating;
do not claim that a mocked test proves a real upstream failure. Report any
concrete access or runtime blocker instead of inventing evidence.


## Implementation batches and token use

The user requested larger coherent implementation batches on 21 November
2026. Use the four delivery chunks in upstream-implementation-plan.md
under "Delivery workflow from 21 November 2026" as the active execution
order.

- Complete the connected production paths for a chunk across affected files
  before broad validation. Include failure handling and caller integration
  in that batch.
- Use cheap targeted compilation or inspection during implementation when
  it resolves a concrete uncertainty. Run the relevant kernel, driver or
  compositor suites at the chunk boundary. A failed check or subsequent
  relevant code change requires affected checks to run again.
- Reuse existing build directories, dependencies and prior evidence for
  unchanged code. Run builds in the background and continue independent
  implementation. Record live process handles and collect their exit codes.
- Read the current checkpoint, active chunk and relevant files. Use targeted
  searches and bounded output. Re-read broader context when a dependency,
  failure or conflicting evidence requires it.
- Keep command output in log files. Inspect failures and a compact result
  summary. Run patch packaging and series verification after the connected
  source changes settle.
- Update one current checkpoint per completed chunk or meaningful blocker.
  Report completed outcomes, remaining dependencies and failed checks.
  Component test counts cannot establish hardware feature completion.
- Continue through ordinary build and test completion within the active
  task. A helper function or passing component suite alone is an intermediate
  checkpoint.
- Surface hardware access and firmware unknowns when discovered. Continue
  independent authorized work while those dependencies remain unresolved.


## Immediate milestone

First achieve manual bidirectional panel switching in the existing niri
session, with presentation and recovery evidence. Design automatic policy
after that milestone passes on hardware. Resume source work toward the
manual path when hardware access is unavailable.
