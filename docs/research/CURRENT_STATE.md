# Advanced Optimus implementation: current state

## Stock-kernel manual round trip observed, 30 November

Boot `68304309-f160-4a75-9077-4b2aff599986` now runs the CI-built candidate
compositor PID 15970. Its executable hash matches the installed CI artifact,
and loaded-module build-ID verification passes. Operator reports "switch is
working". Kernel traces show transaction 1 to NVIDIA and transaction 2 back
to Intel with successful stages. Read-only observation after the operator's
test reports idle, Intel route, transaction 2, no error, native Intel composition,
1920x1200 at 165002 mHz and scale 1.25. No additional switch was triggered.

This is real stock-kernel round-trip execution evidence plus the user's general
success report. Separate physical image/input confirmation for each direction,
performance, logout and recovery acceptance are not implied by that report.
The overall goal remains user-paused. Evidence:
`validation/stock-manual-switch-live.json` and
`validation/stock-manual-switch-kernel.log`.


## Successful physical stock-kernel test boot, 30 November

Operator reports the candidate now boots. Current boot ID is
`68304309-f160-4a75-9077-4b2aff599986`, running unchanged stock
`7.3.6-arch1-1`. All eight required loaded module build IDs match the candidate,
and runtime stack verification passes. NVIDIA reports successful dynamic MUX
initialization, native ACPI mapping 0x8000a450 / display 0x2000 and integrated
route. The active panel is Intel eDP-1 at 1920x1200, 165002 mHz, scale 1.25.

The current compositor PID 2207 is still the distribution binary
`/opt/optimus-manual/backup/niri.packaged`, not the installed CI compositor.
The next step is operator logout and selection of the installed SDDM session
`Optimux (stock kernel module test)`. Another reboot is not needed for this
session change. No switch or logout was triggered during this read-only check.
Physical bidirectional switching on the port remains unverified.

Evidence: `validation/stock-first-successful-boot.json`,
`validation/stock-first-boot-outputs.json`, `validation/stock-first-boot-kernel.log`.


## Emergency-mode boot regression repaired, 30 November

The operator tried the stock-module candidate and reported emergency mode, then
returned to the normal stock entry. Current normal boot is
`72d89223-dd07-4d6d-8626-6b5ab7c30ad1`. The failed pre-root boot has no persistent
journal record. Do not attribute normal-boot service warnings to that attempt.

Confirmed local packaging bug: `stage-local.py` staged stock module files as
absolute symlinks. mkinitcpio retained those links at the same absolute paths
inside initramfs, creating self-links. The prior verifier checked only the eight
new GPU/coordinator modules, and missed 47 broken stock module payloads including
NVMe storage dependencies. This is our packaging regression, not an upstream bug.

Fixed staging to copy real module files, materialized the isolated module-root,
and rebuilt only initramfs. No kernel/compositor compilation or host GPU module
reload was performed. `audit_initramfs.py` now extracts the actual image, rejects
non-regular module payloads, checks all module vermagics, resolves NVMe and GPU
load dependencies, and matches candidate module hashes. The old image fails
with 47 invalid links; the new image passes all 55 module payloads.

Real boot reproduction uses the unmodified stock kernel, the actual complete
candidate initramfs, and the same disposable ext4 disk attached as QEMU NVMe.
No host disk or GPU is passed through. The old image times out on /dev/nvme0n1
and reaches emergency mode. The fixed image detects NVMe, mounts the root disk,
switches root and runs the static PID1 successfully. This validates early root
boot only, not real GPU initialization or physical display handoff.

The tested fixed image is installed at the SAME existing candidate path:
`/opt/optimux/stock-7.3.6-alpha2/initramfs.img`, SHA256
`7cfd6d0eadf4ce319faac171148d34fffeada83226bfb0dd6f44fe930421e8a0`.
Original boot entry IDs remain present. The old failing image is retained under
the candidate's backup directory. No reboot or GPU switch was triggered.
`install-boot.py` now requires the full-image audit and matching actual root-disk
VM boot proof before installing future entries. The overall goal remains
user-paused; this repair responds to the newly reported boot failure.

Evidence: `validation/stock-boot-symlink-root-cause.json`,
`validation/stock-root-boot-before.json` and `.log`,
`validation/stock-root-boot-after.json` and `.log`,
`validation/stock-initramfs-before-audit.log`,
`validation/stock-initramfs-after-audit.json` and
`validation/stock-boot-module-fix-installed.json`.


## Stock-kernel module candidate and Optimux CI installed, 30 November

Normal running kernel: `7.3.6-arch1-1`, boot ID
`b99926dd-a56f-4a16-9d6d-fbaebb048d10`. The live desktop still uses the stock
compositor and original loaded modules. No physical switch or reboot occurred.

The external registry and real paired coordinator now build against stock
headers. Virtual DRM tests exercise actual master drop/reacquisition, paired
authority checks, endpoint withdrawal/republication and module cleanup. The
stock 7.3.6 VM passes without kernel diagnostics. The earlier registry/authority
VM also passed on 6.18.65 LTS. These tests do not touch GPU hardware.

All 35 existing NVIDIA patches apply to isolated 620.73.04 sources. Its stock-SDK
port builds all modules. i915 builds externally from checksum-verified 7.3.6
sources against the installed Arch headers. It keeps epoch state driver-private,
records PSR completion in Intel CRTC state with exact commit identity, and gates
Intel AUX through driver-owned state under the existing AUX mutex. No DRM core
layout, kernel configuration or kernel image was rebuilt. The first i915 external
build needed a trace include-path correction; retained logs distinguish that
failure from the successful build.

The optional candidate is installed at `/opt/optimux/stock-7.3.6-alpha2` with ten
version-matched module files, a verified GPU initramfs and a byte-identical copy
of the normal kernel image. GRUB entry: `Optimux - stock 7.3.6 module test`.
SDDM session: `Optimux (stock kernel module test)`. Existing boot defaults,
stock kernel image and normal session were preserved. The candidate is not
loaded, selected for next boot or hardware-validated. Its session correctly
refuses the currently loaded stock module set.

Private component repository: https://github.com/Nirusaki-Malaal/Optimux.
Pinned niri/Smithay source preparation, cloud compilation, workspace tests,
software EGL tests, coordinator tests and artifact packaging pass in CI run
46354383513. The downloaded prebuilt compositor is installed at
`/opt/optimux/compositor`, SHA256
`0119024a29a1229ef0709ccba328964e7f150cbe467ec1dc68ad51b127b6895d`.
The candidate runtime uses this binary with system 620.73.04 graphics libraries.
No local compositor compilation was used. Corresponding source and build
receipts accompany the CI artifact. The original and generated 3D Optimux
logos are in the component repository assets directory.

GUI release 0.1.0-alpha.3 is installed at `/opt/optimus-control`, pointed at the
stock-module candidate runtime. The application launcher and user command
`optimus-control` use this installation; old user launchers are backed up under
the candidate prefix. GUI process creation is observed. Thirteen release tests
and package checksum verification pass. A screenshot request to the stock
compositor did not produce the requested explicit-path file, so no new GUI
pixel inspection is claimed. Current unsupported compositor errors keep
switching unavailable until the candidate session runs. Auto was not enabled.

Next required work: boot the optional candidate when the user is ready, verify
loaded build IDs and the physical desktop, then validate manual bidirectional
handoff and recovery. Continue hardware acceptance before enabling Auto or
claiming stock-kernel support complete. Further kernel families, fresh-machine
installation, update recipes and lifecycle/performance acceptance remain open.

Evidence: `validation/stock-pair-proof.json`,
`validation/stock-nvidia-module-build.json`,
`validation/stock-i915-module-build-after.log`,
`validation/optimux-ci-compositor-installed.json`,
`validation/stock-installation-checkpoint.json`,
`validation/stock-gui-install.log` and `validation/stock-gui-verify.log`.


## Stock-kernel port and Optimux CI, current continuation

The host now runs stock `7.3.6-arch1-1`, NVIDIA `620.73.04`, and packaged niri.
The old custom kernel is not the currently running environment. No physical
switch has been attempted in this continuation.

The external registry and driver-owned authority callback probe pass in VMs
using unmodified stock 7.3.6 and 6.18.65 LTS images. Kernel images were unchanged.
No host GPU modules were replaced. These are virtual DRM authority/registry
checks, not physical switching evidence. See `kernel-handoff/stock-kernel/`.

The user agreed to automated niri builds, while retaining the requirement that
kernel images must not be rebuilt. The new private GitHub repository is
https://github.com/Nirusaki-Malaal/Optimux. Its local checkout is `release/ci`.
It contains separate compositor recipe/build/installer, tests, docs and assets.
The source recipe reconstructs the exact current niri and Smithay patched trees.
Installer checks and workflow lint pass. The first corrected cloud build is
running as GitHub Actions run 46354383513. Collect its result before claiming
that a cloud-built artifact exists or is installed. The first run failed on an
unresolvable checkout pin; the pin was corrected via verified GitHub objects.

The user requested an image-generated 3D Tux/green GPU logo. The transparent PNG
and original flat SVG are in `release/ci/assets`, with the generation prompt.

The overall installation goal remains active. Coordinator, PSR/AUX and real
driver-module stock-kernel ports still prevent a complete normal-kernel install.
Do not mark the goal complete based on CI or the virtual DRM probe.


## Automatic video hardware validation with loaded phase fix, 30 November

Current boot 36b4b7e1-2ea8-4f05-85db-22d84c89e3e5, niri PID 2112, loads the
phase-admission-retry module build 345b9a1d113fffdc03e7cd8cf40d5fe9227bef73.
The operator manually switched NVIDIA then Intel and explicitly confirmed both
images and working input. Retained reports from 01:14 record native renderer
and window/session continuity. confirm_roundtrip.py archives that actual reply
and verifies the still-current return transaction and native shell readiness;
it does not manufacture a frozen-frame observation or rerun a hardware switch.

Auto is now commissioned and selected for THIS session. Real 4K NVIDIA NVDEC
playback automatically promoted to NVIDIA (transaction 3). The operator confirmed
normal image/input/animations. Deliberate Manual override cleared the return
candidate and paused Auto. It also stopped the first validation harness, which
correctly records failure by external pause, not a hardware failure. After Auto
resumed, the policy returned to Intel (transaction 4), with native shell and
mode/scale readiness verified separately and operator image/input confirmed.
Do not rewrite that harness result as an uninterrupted cycle pass.

A second UNINTERRUPTED cycle used actual Intel VA-API decoding with mpv dimensions
telemetry disabled. General DRM video-engine activity triggered NVIDIA at 19.125s
(transaction 5), the player exited, and policy returned Intel at 86.359s
(transaction 6). The same niri identity, 1920x1200 at 165002 mHz and scale 1.25
were retained, with native composition on both GPUs and shell IPC readiness.
No new held state, negative coordinator stage result or NVIDIA allocation error
was observed in these cycles. This is useful loaded-fix hardware evidence; it
is not a long-duration reliability claim or proof every contention is fixed.

Evidence: validation/auto-phase-fix-cycle/operator-confirmed-cycle.json,
manual-override.json and automatic-return.json in that directory, plus
validation/auto-intel-media-cycle/policy-live-cycle.json. The earlier failed
Auto evidence is preserved separately. Real game coverage is next: user offered
/mnt/files/Farmington Tales, whose old Wine prefix is missing. Wine installation
is running; game test must use an isolated prefix rather than update an existing
user prefix. Do not claim a synthetic app ID is a real game validation.

Auto commissioning remains tied to the current boot/compositor. Reboots/logins
need new commissioning in this experimental rollout. Existing app renderers and
decoders do not migrate just because panel ownership changes. Full logout,
suspend and arbitrary games/browser playback remain unverified.

## Failed live Auto cycle and phase-admission candidate, 30 November

The first commissioned automatic cycle FAILED on real hardware. Do not call
Auto ready. It remains Manual with execution_enabled=false. The operator had
confirmed NVIDIA and Intel manual routes in the prior boot. The 4K-triggered
live promotion reached transaction 11: POST returned -EAGAIN; physical route
query observed NVIDIA; guarded rollback quiescence then returned -ESTALE.
The kernel held resources and niri stopped handoff rendering. The user rebooted.
The current boot is 3515ed10-313f-4612-997c-3ad7add31760, niri PID 1600, native
Intel composition with no cross-GPU compositor path. No recovery was fabricated.
NVIDIA allocation warnings preceded the failure; their causal role is unproven.

Local provider bug: PRE/POST called a one-shot admission path although connector,
master, source and NVIDIA driver locks can refuse with -EAGAIN before firmware
submission. Added a bounded wait for PRE/POST, matching the existing SWITCH
admission protocol. It retries only -EAGAIN with zero RM status, drops all locks
before waiting, revalidates on each attempt, stops immediately on accepted or
uncertain calls, and returns timeout on persistent contention. This addresses
the observed transient-refusal failure path; hardware correction is unverified.
Persistent refusal/failed rollback can still retain resources and is not claimed
solved. Regression coverage checks PRE/POST transient reads, bounded timeout,
nonzero-RM refusal without replay and successful single phase submission.

89 actual kernel component tests pass under UML KASAN/lockdep without diagnostics.
Paired hardware/firmware boundaries are explicit doubles, not physical proof.
The production drm_handoff module compiles. The verified phase-admission-retry
initramfs and module were installed for NEXT BOOT, with a rollback backup. Loaded
module remains the previous build. New build ID is
345b9a1d113fffdc03e7cd8cf40d5fe9227bef73. No reboot or new panel switch was initiated
after the user requested fixing the failure.

Evidence: validation/manual-phase-admission-kasan-manifest.json,
validation/policy-live-cycle.json, validation/policy-live-failure-kernel.log,
validation/phase-admission-retry-candidate.json and
boot-test/manual-stack/phase-admission-retry-installation.json. Auto test harness
now exits immediately if the execution gate closes, stopping only its own player.

Detection/service evidence before live actuation: 49 Python regression tests
passed; 790 real private IPC requests plus bounded slow clients, disconnects,
restarts and SIGKILL recovery passed without panel actuation. Actual synthetic
3840x2160 H264 playback verified direct NVIDIA NVDEC, Intel VA-API and Intel
hardware-video detection without mpv metadata. General Intel video-engine demand
can include lower-resolution media because DRM counters do not expose dimensions.
mpv dimensions/playback telemetry is installed. Existing decoder devices do not
migrate merely because the physical panel switches. Firefox/VLC playback and
real game-triggered end-to-end cycles are not verified.

## Auto policy and Optimus Control integration, 29 November

Implemented the policy/ session service, pure monotonic decision engine and
commissioning-gated executor, plus the GPUI Manual/Auto controls and app-rule
picker. Installed GUI and optimus-policy CLI. Niri startup now launches the
observer; closing the GUI leaves policy alive. Private same-user Unix IPC,
persisted mode/rules, log rotation and compositor pidfd lifecycle are wired.
Auto is currently selected in Observe rollout, execution_enabled=false. No
hardware transition was initiated by this implementation's automatic controller.
The UI explicitly says that automatic hardware switching is not enabled yet.

Inputs include niri topology/windows/capture events, lid, logind session state,
sleep/shutdown preparation and AC. Externally launched app leases use PID/start
identity and verified NVIDIA graphics-engine counter deltas, not merely GPU FDs.
Unknown rendering/liveness inhibits decisions. Shell/compositor/UI are excluded.
Initial steam_app_* rule matches game IDs, not the launcher. Process-group/cgroup
tracking and managed game launch remain work. Timing defaults are 2s/15s/60s/120s.
The service caches observations and restarts qualification on blockers/gaps.

The executor is wired but requires operator-verified Intel and NVIDIA reports
from this boot, compositor PID and kernel; commissioning is bound to compositor
hash as well. It revalidates admission and current demand before submission,
uses existing switch-test, preserves mode/scale, then waits for route, native
shell handles and shell IPC readiness. In-flight work survives UI closure and
service stop waits for admitted work to finish. Manual UI selection pauses Auto;
external stable route changes pause it too. A shared nonblocking lock in both
installed/staged helpers rejects simultaneous GUI/CLI operations. Software-only
reports were actually supplied to commissioning and correctly rejected.

Eleven policy/commissioning tests and the GPUI gating test pass. Real CLI IPC,
rule add/remove persistence, capture event observation, session discovery, Intel
shell readiness and helper contention checks passed without an automatic switch.
Actual Auto UI screenshot inspected: validation/optimus-control-auto.png.
Evidence: validation/policy-*.json/log, validation/gpui-auto-*.log,
validation/auto-policy-installation.json. Docs and current limitations are in
policy/README.md. Live automatic cycles, process-tree ownership, telemetry
coverage and full lifecycle stress are not claimed complete.

## Automatic switching research and policy design, 29 November

User requested Windows behavior research and formulation of automatic policy.
Added section 11 to upstream-implementation-plan.md with primary NVIDIA,
Microsoft ADS/CASO and Linux DRM sources. It distinguishes NVIDIA's documented
profile-driven behavior, optional newer Windows OS coordination, and our own
unmeasured proposed timing defaults. Rendering GPU selection is separate from
panel ownership. Proposed Auto uses qualified application leases on AC, excludes
compositor/shell/UI feedback, retains demand through Alt-Tab, and delays Intel
return after the last lease ends. Manual modes override policy. All execution
continues through a single guarded coordinator with existing blockers/recovery.

Proposed tuning defaults are 2s qualification, 15s return delay, 60s minimum
residence and 120s recoverable-failure backoff, not claimed Windows internals.
Live sensing, process renderer provenance, capture/session/power inhibitors,
shared manual/automatic serialization and verified shell readiness remain work.
Existing standalone policy tests do not constitute a running detector/service.
Observe mode is the first rollout; no daemon or automatic actuator was enabled.
Fresh-NVIDIA reverse bootstrap and unresolved lifecycle/reliability cases remain
capability gates rather than being hidden by policy.

## GPUI Optimus Control installed, 29 November

User requested a native NVIDIA-style switch interface using GPUI. Built the
standalone Rust app in gpu-switch-ui using released GPUI 0.2.2 with Wayland.
The dark/lime interface shows live panel GPU, refresh, scale, resolution and
composition/scanout locality. Intel/NVIDIA cards invoke the existing switch-test
helper, show progress/results and provide a bounded activity drawer. Status
polls and helper execution stay off the UI thread. Unchanged status does not
request redraw. Pending/held/error states, same-GPU selections and unsupported
fresh-NVIDIA bootstrap are guarded. Switches are revalidated at click execution.
Closing the window does not cancel the hardware transaction. Single-instance
locking prevents duplicate GUI instances. No automatic policy added.

Installed ~/.local/bin/optimus-control, binary under ~/.local/lib/optimus-control,
desktop entry dev.optimus.Control.desktop and a custom lime GPU icon. The launcher
selects the session user's niri socket and launches through niri's GPU environment.
GPUI dependencies build in /home/nirusaki/.cache/optimus-research/gpui-switch,
keeping the nearly full project partition clear. Locked libc0.2.189/mio1.2.4 avoid
old GPUI xattr0.2.3 compatibility failure with current libc's removed ENOATTR.
No shared registry sources were edited.

Build and gating test pass, real --status works, desktop entry validates, and
the actual GUI rendered and was inspected in saved screenshots. While the GUI
was open, an Intel switch was requested through it and helper report
20261129-201314-intel.json reached software_route_settled_visibility_unverified.
Noctalia migration requested native Intel relaunch and its live render handles
match renderD128. This is not operator proof of physical image quality.
Source/readme: gpu-switch-ui. Build/test/status/screenshot/install evidence:
validation/gpui-*.json, validation/gpui-*.log,
validation/optimus-control-ui{,-ready}.png. Latest installed build includes an
explicit Wayland window title; the already-open window was left undisturbed.

## Shell disappearance during GPU switching, 29 November

Switch report 20261129-200056-nvidia.json records shell_exit_timeout for old
Noctalia PID1710. The helper intentionally requested a renderer migration,
waited only five seconds, then abandoned relaunch. No Noctalia coredump was
found. This is a confirmed helper lifecycle bug; absence of a coredump does
not rule out unrelated crash paths. User clarified this occurs during GPU
switching, not system shutdown.

Restored the shell through niri and the panel-aware launcher. Subsequent
operator switching returned to Intel; latest observed Noctalia13068 renders
on Intel, matching niri. Updated both installed/staged helpers: before SIGTERM,
start a detached waiter holding a duplicated pidfd. It waits for exact process
exit and then requests native launch through niri, even if helper's five-second
observation expires or terminal is interrupted. No forced kill. Request failures
are logged to ~/.local/state/optimus-manual/shell-migration.log. Report records
waiter PID and restart pending, not a false successful readiness claim.

Regression used an actual subprocess exiting after 5.32 seconds: launch callback
ran exactly once after exit. This tests wait/relaunch lifecycle only, not GPU
hardware. New helper physical-switch validation remains pending. Migration still
restarts the shell to change renderer; it is not seamless in-process migration.
Evidence: validation/noctalia-switch-exit-timeout.json. Previous helper backups:
validation/shell-late-exit-helper-before-*.

## Noctalia widgets after NVIDIA logout/login, 29 November

Plugins were still installed and enabled. Desktop visualizer and Clearclock
placements were explicitly bound to eDP-1. Fresh NVIDIA login exposes eDP-2,
and Noctalia intentionally hides widgets whose bound output is unavailable.
This is a local connector-identity integration issue, not an upstream plugin
loss reproduction. Both live widget output fields were changed through
Noctalia IPC to eDP-2; config-get confirms the two types and new bindings.

Installed tools/noctalia-panel/launch.py for niri startup and post-switch shell
migration. On the verified PHN16-71 only, it waits briefly for exactly one active
paired internal output and remaps only desktop widget bindings from eDP-1/eDP-2
to that output before executing Noctalia with its inherited native GPU environment.
Other monitors, widget properties, plugin enablement and lockscreen placements
are preserved. Exact state-file backups are made before future launcher edits;
atomic replacement follows TOML parse validation. Repair errors still launch
the shell. Niri config validation passed. Synthetic roundtrip/isolation checks
and real settings roundtrip passed; current dry-run reports zero further edits.
The upcoming logout/login path remains unverified by an actual new session.
Backup niri config and helper copies: validation/noctalia-panel-*.before*.

## Combined niri/Noctalia idle-entry hitch repair, 29 November

User reports the first hot-corner overview after a while briefly hitches on
switched NVIDIA, unlike Intel/native NVIDIA. niri1510 rendered/scanned out on
NVIDIA, but Noctalia1680 still held four Intel renderD128 descriptors. Restarted
only the shell through niri's adopted native environment. New Noctalia31864
opens only NVIDIA renderD129. User confirms first-entry hitch no longer appears.

Matched 32-transition, 0.15-second-dwell workloads before/after show shadow
copies 399 per sample before, 60-68 after (84.0 percent mean reduction).
Completion windows improved from 106-138 FPS to 162-163 FPS; prepare p95 fell
from 0.89-0.95 ms to 0.47-0.51 ms. CPU transfer attempts remain zero. This is
not proof of sustained 165 FPS or every workload being resolved. Evidence and
limits: validation/noctalia-shell-native-migration.json.

Installed migration in both /opt and staged switch-test copies. After a settled
handoff, inspect only same-user, same-Wayland-display Noctalia processes. If
exactly one shell has render handles and none match niri's active renderer,
terminate it using pidfd and wait up to five seconds, then spawn through niri.
Already-native, absent, ambiguous or unknown renderer processes are untouched.
Failure is separately reported without claiming the GPU handoff failed or
sending a forced kill. No user apps are restarted. Syntax/help and the real
already-native fast path passed as session user nirusaki. Initial fast-path
check run as root found no same-user shell; rerunning with correct session UID
passed. Future physical-switch migration branch still needs runtime validation.
Backups: switch-helper-update/shell-backup-20261129T142215Z.

Added private tracefs cold/warm overview collector, executed with a 20-second
no-command interval. Workload and route checks passed. Continuous DRM events
were present during that interval, so it does not prove GPU power-idle entry.
Trace and identities: validation/idle-overview-1795962208718904622.{json,trace}.
No compositor binary or driver was changed for this repair.

## Retained panel investigation deferred; teardown bugs prioritized, 29 November

User requested frozen-image switching without a black interval, then explicitly
said to leave that work and fix remaining bugs. No seamless mode is implemented
or claimed. The live Intel panel debug status reports PSR=no, Panel Replay=no;
saved in validation/panel-retention-psr-status.txt. This is driver-reported
capability, not proof that undocumented firmware retention is impossible.
The existing blanking plan detaches the source connector and disables its CRTC;
NVIDIA paired PRE/POST explicitly skip self refresh. Do not remove source drain
or enable an undocumented retention sequence based only on Windows behavior.

Added elapsed_us to each provider stage log and built the real x86 coordinator
modules successfully. This instrumentation is source/build only, not installed
in the running kernel. Source backup: validation/panel-retention-provider.before.c;
build log: validation/panel-retention-core-build.log. New read-only
shutdown-debug/handoff-timings.py groups exact boot transaction records; journal
record gaps are not optical blackout measurements. Baseline saved in
validation/panel-retention-before-timings.json for boot d98dce58.

Next focus: NVIDIA flip completion during compositor/greeter teardown. In the
existing fallback, a blocking commit waits three seconds, then force-drains the
flip list through the same callback function as real events. Late hardware
callbacks can encounter an empty queue, matching the observed nv_flip==NULL
warning. This source path explains a possible secondary warning, but neither
the missing completion nor the shutdown hang is proven resolved. Simply hiding
the warning or reducing the timeout would not fix the completion problem.

## Reboot test evidence, 29 November 19:38 IST

Previous boot d98dce58 completed the userspace reboot sequence at 19:36:18;
new boot 35d1512e began at 19:36:38. Persistent journal still ends when
journald stops and does not contain late device shutdown callbacks, despite
initcall_debug having been enabled. No blocked-task or permanent driver hang
is proven by these logs. Manual power intervention has not been established.

A real NVIDIA DRM head-0 flip-event timeout occurred at 19:36:17 during
shutdown, followed by nv_flip == NULL in __nv_drm_handle_flip_event and the
NVKMS callback path. Similar head-0/head-3 timeouts occurred after the last
NVIDIA switch at 19:31:45 and 19:31:56. This demonstrates a display completion
failure, not its root cause or proof of the reported late shutdown hang.
User manager killed niri PID32159 at 19:36:13. Further source investigation
should follow flip completion during compositor/greeter teardown. No driver
fix installed. Evidence: validation/shutdown-20261129T140813Z.

## Shutdown hang investigation, 29 November

User confirms the hang occurs during shutdown after switching, before restart.
Boot 0414d7d9 reached System Reboot and stopped journald at 10:46:09.
Last recorded route transaction was successful NVIDIA tx3/op27, with Intel AUX
reserved as expected on NVIDIA. The final journal does not include device
shutdown callbacks, so it cannot identify the blocking driver. Older boot
db25b0b6 has NVIDIA head-3 flip timeouts; those are not established as the
cause of this shutdown hang. No upstream reproduction or root cause claimed.

The native coordinator intentionally refuses unbind while NVIDIA retains AUX.
Successful transactions release per-transaction driver pins, but persistent
DRM file references remain until safe teardown. This is a candidate to trace,
not evidence of a pin-drain deadlock. Do not bypass the drain or free uncertain
hardware reservations as a speculative fix.

shutdown-debug/collect.py captures logs and live identities without switching
or rebooting. Syntax check and read-only collection passed; evidence is in
validation/shutdown-20261129T140004Z. --arm enables the kernel's existing
per-device shutdown logging through initcall_debug and console loglevel for
this boot only, preserving restoration values. It does not reboot. Root arming
is untested here: sudo is blocked by NoNewPrivs, and kernel/runtime source
files are root owned. The user must run the arming action from a root-capable
terminal before the next scheduled shutdown test. The kernel source confirms
drivers/base/core.c device_shutdown emits device names with initcall_debug.
Console output may be lost once the display shuts down; it is not guaranteed
persistent evidence. No hang fix is installed yet.

## Persistent login mode and scale fix, 29 November

User clarified the NVIDIA logout/login regression is refresh rate and fractional
scaling changing. The config matched only the panel EDID identity, which was
Unknown in the earlier fresh NVIDIA login observation. Added eDP-1 and eDP-2
fallback profiles with the same 1920x1200@165.002 mode, scale 1.25, normal
transform and origin. Removed the explicit Intel render-drm-device pin that
prevented startup native GPU adoption. Config validated before atomic install.
Live IPC after reload confirms 165002 mHz and scale 1.25. The route changed
from NVIDIA/card0 to Intel/card1 during observation; final renderer is renderD128.
This config edit does not invoke a physical GPU switch, and concurrent switching
was not attributed to the config repair.
No compositor restart, logout or physical switch was triggered. A new login
with this config still needs hardware verification. This is a local config
repair, not proof of an upstream EDID bug or resolution of frame pacing.
Backup, installed config and IPC evidence: validation/login-output-config-20261129T135622Z.

## Native startup candidate ready for login verification, 29 November

Release revision native-startup-events is installed. Both startup, activation
and deferred connector paths adopt the sole active panel GPU. Inactive paired
eDP connections are filtered using the current-boot verified route tracker on
the exact Predator manual runtime. The 24-patch verifier reproduces the source.
Final release build, config validation and the session launch verifier pass
against currently loaded driver build IDs. Logout/login is sufficient to load
this compositor. Full fresh-login keyboard/cursor behavior remains unverified.
The user requested trying logout after installation. No logout was triggered.

The live Noctalia restart already moved its renderer from Intel to NVIDIA.
Matched before/after 32-transition reports and limits are recorded in
validation/noctalia-native-latency-comparison.json. Native shell launch removes
a measured source of cross-GPU transfer overhead. Full smooth 165 Hz completion
has not been established for all workloads or sessions.

## Native shell migration and fresh-session startup, 29 November

The user reports cursor and keyboard failure after NVIDIA switch then logout
and login. Source inspection found that initial startup selected the boot GPU
as default even if another GPU drove the internal panel, and both DRM endpoints
could be advertised as connected despite one physical panel.

Startup candidates now adopt native GPU defaults from the sole active panel,
including inactive-session activation and deferred device/connector arrival.
They reuse the handoff adoption code and respect an explicit primary GPU config.
On the exact Predator manual runtime, the root-owned current-boot completed
route record filters inactive eDP startup connections. This prevents creation
of an invisible second logical panel. This uses the same route tracker as SDDM.
Fresh-login cursor/keyboard validation remains pending.

Live Noctalia process 1647 used Intel renderD128 despite active NVIDIA scanout.
Restarted only Noctalia through niri's native NVIDIA spawn environment. New
process 29101 opened NVIDIA renderD129. In matched 32-transition workloads,
completion windows improved from 114-121 to 147-156 FPS. Render-submit p95
fell from 3.77-3.84 to 3.24-3.46 ms. GPU shadows per two-second window fell
from 369-374 to 121-146. CPU transfer attempts remained zero.
Sustained 165 Hz is still unverified. See
validation/noctalia-native-latency-comparison.json. The comparison uses the
same running compositor and boot and does not validate new startup code.

## First verified Intel to NVIDIA to Intel round trip, 29 November

The user reports both directions succeeded. Reports 20261129-102817-nvidia.json
and 20261129-102825-intel.json both record physical_manual_route_confirmed,
visible frame and live input confirmation, with unchanged compositor PID 1569
and boot 0414d7d9. Current scanout and compositor default renderer are Intel.
The reverse source wake restored panel/AUX and PRE succeeded. SWITCH admission
succeeded on attempt two, then route verification, POST, destination enable,
query and presentation all succeeded. AUX ownership was released on Intel.

Preserved reports and kernel trace are in validation/manual-roundtrip-0414d7d9.
This verifies one operator-confirmed physical round trip in one session.
Repeated cycles, failure recovery, fresh NVIDIA login and sustained smooth
165 Hz pacing across those scenarios remain separate validation work.

## Reverse admission retry after source wake succeeds, 29 November

Boot fe5d347b and 20261129-102032-intel.json show that the source-wake helper
restored source panel/AUX after an unreadable DPCD power register. Reverse
PRE returned success. SWITCH then returned -EAGAIN with uncertainty clear.
There was no internal firmware I2C error in this attempt. QUERY still observed
NVIDIA. ABORT returned -ENOTRECOVERABLE because a successful PRE had already
been recorded. This differs from the earlier submitted I2C failure.
The exact pre-submission refusal branch has not been identified.

Added a bounded source-switch admission retry for -EAGAIN with zero RM status.
Each attempt releases all locks. Successful submission and submitted/uncertain
errors terminate immediately. Deadline expiry is -ETIMEDOUT. Single-attempt
API behavior is preserved for existing callers. The physical provider uses the
new helper with its existing three-second drain timeout. Diagnostic messages
record attempts and expiry without claiming a completed physical switch.

The 89-case KASAN/lockdep component run passes without diagnostics, including
transient pre-submission refusal, timeout without a firmware submission and
terminal submission error without retry. Driver callbacks in these cases are
test doubles. Production modules compile with W=1.
Installed coordinator and extracted/verified initramfs revision
switch-admission-retry for next boot. Existing source-wake modeset and pacing
clock correction are retained. Backup and rollback manifest are under
revisions/switch-admission-retry/installation-backup. Reboot and physical reverse
switch verification are required. A failed admission deadline after PRE can
still retain the transaction. Automatic recovery after PRE remains unresolved.
Evidence is validation/reverse-source-wake-failure-fe5d347b and
validation/reverse-switch-admission-kasan-manifest.json.

## Reverse source wake revision after real failure, 29 November

The last requested Intel return on boot ae05a868 reproduced forward-route
success followed by source disable and reverse SWITCH returning RM I2C error
0x14. NVIDIA return was rejected because the transaction was held/uncertain.
Both connector outputs were disabled and the user rebooted. Complete evidence
is validation/reverse-switch-live-1795927333995484783.

Source-power revision 33 had required a readable DPCD 0x600 register before
restoring D0, but boot 17ea48e9 demonstrated that AUX itself can be inaccessible
after detach. Revision 35 now checks the AUX ownership gate, then wakes the
source panel with the existing DP power API when the first read is unavailable.
It requires a successful D0 readback before issuing reverse PRE. A readable D0
source needs no wake. Unknown readable power states and blocked AUX reject.
This is a candidate correction of the demonstrated failed precondition,
not a verified explanation of the closed-firmware I2C error.

Actual-helper source-extraction tests with mocked AUX/power pass. Existing
dispatch, phase and AUX tests pass. Full NVIDIA module build, 35-patch source
reproduction and extracted initramfs verification pass. Candidate
reverse-source-wake is installed for the next boot, with rollback backups in
revisions/reverse-source-wake/installation-backup. The pacing clock correction
is retained. The current session uses the old loaded modeset module until reboot.
Physical bidirectional switching and source recovery remain unverified.

## Forward black frame and failed source-power recovery, 29 November

Actual switch report 20261129-100017-nvidia.json and boot 17ea48e9 show forward
SWITCH, route verification, POST and ENABLE returning success. PRESENT returned
-EIO after the operator reported an absent/corrupt frame. Recovery then disabled
NVIDIA and failed reverse PRE with -EAGAIN. The modeset log explicitly reports
AUX read failed at DPCD 0x600 and source sink power read failed. The transaction
held its resources, and the user rebooted. No reverse firmware switch was
submitted in that recovery attempt.

The source-power candidate therefore failed the hardware recovery test. Its
assumption that DPCD power remains readable after source disable was disproven.
This does not establish the cause of the earlier forward black frame, since
the new power helper is called only on reverse PRE. Do not attribute forward
blanking to that helper without further evidence.

Rolled back the source-power boot modules, stack manifests and initramfs from
its installation backups. The clock-domain correction remains installed.
Loaded modules stay as booted until reboot. Source-power source/patches remain
experimental evidence and are not the installed modeset version after rollback.
Full original kernel and compositor logs are in validation/panel-black-20261129.
Rollback evidence is validation/reverse-source-power-rollback.json.
Current post-reboot session uses Intel. No further physical switch was triggered.

## Remaining frame-pacing investigation, 29 November

The user explicitly requested continuing the smooth 165 Hz objective after
the partial clock-correction improvement. Live NVIDIA overview wait sampling
observed the main thread mostly in epoll, with no sampled kernel blocking
stack. This includes dwell time and cannot attribute every stall.

A dedicated DRM event trace measured same-sequence vblank-to-flip-delivery
median 4.215 ms and p95 5.721 ms. Initial absolute timestamp-age calculations
mixed the default trace clock with DRM monotonic and are marked invalid in
the report. The relative same-clock event differences remain usable.
A second function trace explicitly uses mono. KAPI callback-to-DRM delivery
is measured separately in validation/flip-event-dispatch-summary.json.
The gap precedes the KAPI event callback, so reducing code inside that
callback is not supported by current evidence.

Compositor revision render-stages is built and installed. It reports bounded
p95 CPU wall times for preparation/import, scene generation, DRM composition,
explicit GPU waits, and queueing. These are not GPU timer query durations.
All 22 compositor patches reproduce the current source. Config validation
passes. The current session still runs vrr-clock, identified separately in
benchmark reports using --allow-running-build. The benchmark defaults continue
to require installed/running identity agreement.

A reboot is already required for the installed reverse-source-power modeset
candidate. That reboot also loads render-stages. Next NVIDIA animation tests
must inspect its stage timing fields before another performance mutation.
The goal remains unachieved. Native 165 Hz pacing, mouse visibility after login
and physical Intel return still need hardware validation.

## NVIDIA to Intel source power candidate, 29 November

The user requested the reverse-switch fix after observing pacing improvement.
Candidate reverse-source-power reads DPCD SET_POWER before reverse PRE while
NVIDIA still owns AUX. If the sink is D3, the existing DP power API restores
D0 and a second AUX read verifies it. Failed reads, unexpected power values,
or failed D0 verification reject PRE before firmware submission. Only the
paired kernel reverse PRE path calls this helper. A D0 sink needs no power write.
This targets the hypothesis that head detach removes sink accessibility before
the firmware reverse-switch I2C operation. Hardware cause remains unconfirmed.

Full NVIDIA module build passes. Extracted helper and dispatch tests pass,
including D3 restoration, failed reads, failed restoration, and admission
failure preserving AUX state. AUX/power operations are mocked in these tests.
All 34 immutable NVIDIA patches reproduce the tracked source tree.
The new modeset module and extracted/verified initramfs are installed with
rollback backups under revisions/reverse-source-power/installation-backup.
The NVIDIA DRM clock fix remains installed. Reboot is required to load the
new modeset build. Physical Intel return is still unverified and must not be
reported complete. See validation/reverse-source-power-candidate.json and
validation/reverse-source-power-install.log.

## Clock-domain candidate installed for next boot, 29 November

NVIDIA patch 32 converts the NVKMS raw clock timestamp at the DRM boundary.
All 32 NVIDIA patches reproduce 65 modified files against pinned upstream
preimages. The full NVIDIA modules build and extracted initramfs verification
pass. The boot module and initramfs are installed with rollback backups under
revisions/vblank-clock-domain/installation-backup. Current loaded driver remains
the pre-correction version. Reboot into Optimus manual test is required before
the session module identity gate and pacing tests can validate this candidate.

Compositor revision vrr-clock is now installed successfully. Its frame clock
retains the destination compositor's VRR setting. The 21-patch source verifier
and user configuration validation pass. No claim of smooth 165 Hz is made.

The November 24 settled NVIDIA benchmark captured a raw/monotonic separation
of 49.44 ms. Sequence age measured about 53 ms in monotonic and 3.55 ms in raw.
This supports the source-diagnosed clock mismatch on the running custom stack.
It does not establish the post-fix pacing outcome or reproduce the complete
stock upstream driver environment. Upstream issue/PR reproduction remains open.
See validation/nvidia-cursor-build-benchmark-summary.json and
validation/vblank-clock-installation.log.

## Frame pacing goal and clock-domain candidate, 24 November

The active goal requires smooth NVIDIA 165 Hz presentation after handoff and
fresh login, with active-animation DRM intervals and operator confirmation.
Source inspection identified an unconverted raw-clock timestamp path from
RM PLATFORM_API correlation through NVKMS GetVblankTimestamp into the DRM
get_vblank_timestamp callback. DRM and niri consume monotonic timestamps.
The current passive Intel sequence probe measures monotonic minus raw at
approximately -86 ms. This establishes clock separation on this machine.
It does not establish the live NVIDIA timestamp error or prove pacing causality.

A candidate converts nonzero NVKMS timestamps into the monotonic domain in
the NVIDIA DRM vblank callback, sampling both clocks while IRQs are disabled.
The full NVIDIA module build passes. The nvidia-drm-only attempt compiled
the object but failed modpost because peer module symbols were unavailable.
The compiled candidate is retained under revisions/vblank-clock-domain.
It is staged separately and has not replaced loaded or boot modules.
Source chain and build identity are in validation/nvidia-vblank-clock-candidate.json.
Real upstream hardware reproduction and any issue/PR remain pending.

The passive drm-refresh tool now reports raw/monotonic separation and
sequence age in each clock domain. The handoff compositor candidate now
initializes its frame clock from destination VRR state. This preserves an
enabled destination's state and does not enable VRR in a config that disables it.

## Intermittent cursor candidate installed, 24 November

The user reports cursor disappearance after NVIDIA switch, logout and login.
Release candidate cursor-composition now disables cursor-plane scanout for
NVIDIA outputs in the manual runtime and draws the cursor in the main GPU
composition. Device driver identity is queried at surface creation.
Client-provided cursor surfaces and drag icons participate in the existing
DMA-BUF pre-import path. This is a workaround for the observed disappearance,
with extra cursor composition work. Physical disappearance is still unverified.
Configuration validation and the 20-patch source reproduction check pass.

Live NVIDIA DRM parameters are modeset=Y, fbdev=N and vblank=Y. The current
desktop is Intel at scale 1.25. VRR is supported and disabled on that active
output. No variable-refresh-rate setting exists in the panel config.
The handoff code also initializes the new frame clock with vrr=false, which
must be addressed before advertising seamless VRR handoff. NVIDIA VRR and
G-SYNC activation remain unverified. Performance completion remains open.

## Fractional scale after NVIDIA logout and login, 24 November

The user clarified that scale and mouse glitches happen after switching to
NVIDIA, logging out and logging in again. The output config selected eDP-1
and therefore could miss the NVIDIA connector eDP-2 at fresh startup.
Changed that selector to the existing niri physical panel identity
AU Optronics 0xD7A7 Unknown. Scale stays configured at 1.25 with logical
1536 by 960 dimensions. Installed niri validates this config and the current
Intel session reports those dimensions. NVIDIA fresh-login validation and
the precise mouse symptom remain pending. Backup is
/home/nirusaki/.config/niri/config.kdl.before-panel-identity.
Evidence is validation/panel-login-scale-fix.json.

## Weston logout, Intel return and frame pacing, 23 November

SDDM now invokes the panel-aware Weston launcher. On the matched manual kernel
and Predator board it selects NVIDIA when NVIDIA eDP reports connected and
Intel eDP is disabled. That branch uses the test kernel's matching NVIDIA
620.70.06 EGL and GBM libraries. Otherwise the launcher uses the existing
Intel greeter. The selector passed on both observed connector states and the
Intel greeter opened eDP-1 on the current boot. A real logout from NVIDIA is
still required to establish that the greeter displays and accepts input.

The NVIDIA overview trace recorded 708 page flips. Of 707 sequence steps,
12 were one refresh, 369 were two, and 304 were three. This run includes
overview transitions and dwell. A separate run recorded roughly 70 to 78
completion FPS, 18.5 ms p95 completion intervals, 2.8 to 3.4 ms p95 submission
time and zero CPU transfer attempts. The pacing candidate skips redundant
effect texture import work, caches renderer vendor detection, and records
active-animation DRM intervals, sequence gaps and callback delay. These
changes are installed in the release build and still need an NVIDIA run
against the same workload after the next login.

Both recorded Intel returns failed inside the NVIDIA firmware switch command
with status 0x14 after source disable and successful PRE. The matched panel
reports no PSR or Panel Replay capability. The documented skip-sideband
flag is for PSR panels. The GPIO diagnostic returned the same value before
and after both directions, so it cannot resolve the firmware failure.
See validation/manual-quality-and-reverse-20261122/kernel.log and the saved
Intel switch reports. A verified physical Intel return remains open.


## First fully operator-confirmed NVIDIA direction and measured overview slowdown

Report20261122-105312-nvidia.json now records physical_manual_route_confirmed,
visible frame and live input confirmation in the same bootb1872570 and niri
PID89376. Native default render, composition and NVIDIA panel scanout are active.
A fresh client launched THROUGH niri's action spawn path, without GPU selectors
added by the probe, reports RTX4050/renderD129 and passes an actual GL pixel
check. This closes the earlier native-new-client launch-policy evidence gap for
niri-spawned clients. D-Bus activation remains outside that proven scope.
Copies of reports and summary are in validation/forward-confirmed-and-overview-profile.

Actual passive NVIDIA hardware sequence rate was164.772Hz. The user reports
noticeable hot-corner overview lag. A controlled16-transition overview run,
450ms dwell and original overview state restored, retained windows and GPU
route. The profiled run has56-62 completion FPS windows, median completion
intervals14.9-17.5ms, p95 intervals24-30.5ms and render-submit p955.6-11.8ms
against a6.06ms165Hz budget. The workload includes dwell/idle and cannot be
called peak animation FPS. Both controlled runs recorded zero CPU transfer
attempts. GPU shadow copies occurred. NVIDIA clock samples stayed P8 at low
clocks; causality is unproven. This is a performance problem despite correct
hardware refresh. Do not attribute it to CPU copying or claim it is fixed.
Evidence: overview-workload-1795325394245336682.json,
overview-workload-1795325461410573678.json and nvidia-overview-clocks.csv.

Collector now decodes journal MESSAGE byte arrays and ANSI coloring and parses
keys containing digits, including p50/p95. Read-only measurement does not switch
GPUs. Intel return is still unresolved at firmware SWITCH/I2C0x14. GPIO MXDS
readbacks were1 before/after BOTH successful forward and failed reverse, so
that GPIO is not demonstrated to be a route oracle. No uncertainty/hold was
cleared based on it. Further work: overview performance/GPU scheduling and
firmware reverse sequencing; bidirectional completion and recovery are not proven.


## Aligned GPU transfers and timing instrumentation installed

The user's no-CPU-copy and timing requirements are active acceptance criteria.
A direct native probe confirms: Intel 257x129 linear pitch1028 imports on NVIDIA
with row shearing; a valid logical257 view of an allocation with pitch1280
imports correctly without CPU copying. Direct tiled import is rejected. This
led to GPU shadow conversion into padded linear shared allocations while keeping
logical image dimensions unchanged. Unsafe direct imports are rejected; aligned
linear shadows can be sampled by NVIDIA. Old compatibility flag name remains,
but its common path now selects GPU conversion rather than CPU round-trips.

Acquire-fence synchronization was added before effects borrow GPU-transferred
textures. The real Intel linear/X-tiled source test passes with CPU fallback
explicitly forbidden via OPTIMUS_REQUIRE_GPU_TRANSFER=1. See
validation/manual-gpu-only-fence-test.log and client-import-aligned-direct-no-cpu.log
(the latter passes linear and rejects the direct tiled case, so its overall
exit is failure). Installed runtime retains an observable CPU fallback for
unsupported cases. Do not claim all desktop workloads are CPU-copy-free yet.

Timing instrumentation reports bounded two-second callback completion FPS,
interval p50/p95, render-submit p95, submit-over-budget samples and in-process
GPU-shadow/CPU-transfer-attempt counters. These include idle/scheduling and are
not GPU timer-query measurements or proven scanout misses. A prior duplicate
field/counter insertion caused a compile failure; it was corrected, including
a regression checking single counting and bounded samples. Timing/counter and
route-timer reset tests pass. The output's vblank-throttle history/timer is reset
on physical route adoption instead of carrying old CRTC timing across GPUs.

A passive hardware CRTC sampler and collector are in tools/native-client-probe.
Actual Intel baseline was164.6Hz. Baseline collector evidence has no compositor
metrics because the instrumented binary was not yet running; do not invent
NVIDIA FPS from configured165Hz. The same active-animation workload must be
measured on both routes after loading this candidate.

Default-feature compositor build, user config validation, all16 niri patches
and the GPU-only native test pass. Smithay patch3 and source manifest package
the dependency changes. Candidate aligned-gpu-timings is installed atomically,
backup under revisions/aligned-gpu-timings. Runtime session/dispatch enable the
timing target filter. No running compositor was restarted and no physical switch
was triggered. One relog loads this compositor; no reboot required. See
boot-test/manual-stack/aligned-gpu-installation.json. Intel-return I2C error
remains unresolved; native client selection through actual niri launches,
physical blur/quality, performance and bidirectional recovery remain unverified.


## Native client probe and passive firmware diagnostics ready

A small real Wayland/EGL client in tools/native-client-probe creates a GLES
context and verifies a rendered pixel, without a window or hardware switch.
Under the current Intel desktop it reports Intel/renderD128 normally and
NVIDIA GeForce RTX4050/renderD129 with the new policy's NVIDIA preferences.
Both actual GPU pixel checks pass. Evidence is in validation/native-client-
intel-baseline.log and native-client-nvidia-launch-preference.log. This verifies
native GPU context creation under those preferences, not yet the post-handoff
niri spawn policy or a complete NVIDIA physical desktop. The next native-client
check must run through niri's spawn path after the candidate is loaded and
committed, without explicitly overriding GPU selection in the probe process.

Passive MXDS(0) before/after-switch diagnostics are now installed in the test
module tree and verified extracted initramfs. All89 KASAN/lockdep component
tests pass; W=1 modules compile. The unbound coordinator had no open control
FDs and zero control-module users. Only idle coordinator modules were removed
without force and reloaded. Post-observer confirms matching module identities,
the same bootb14f54b4 and same compositorPID1557, with no switch triggered.
The older compositor remains running, so candidate_loaded as a whole is false.
No reboot is required; one user relog is needed for native-gpu-defaults.
See boot-test/manual-stack/mux-gpio-installation.json, mux-gpio-idle-reload.json
and validation/manual-mux-gpio-install.log. Runtime candidate label may show
passive-mux-gpio while niri manifest retains verified_route_promotes_default_gpu.

The new diagnostic is not a reverse-switch fix. Existing Intel-return firmware
I2C failure remains unresolved. A future controlled failure can now distinguish
raw GPIO before and after the failed switch, without converting a GPIO reading
into a quiescence proof or releasing held resources. No new physical success,
blur verification or refresh-performance result is claimed.


## Native GPU defaults implemented, physical verification pending

Candidate native-gpu-defaults promotes primary_node/primary_render_node and
publishes default DMA-BUF feedback for the active device only after the kernel
transaction has settled on a known route and compositor adoption succeeds.
Feedback remains within the startup global's advertised format codes. A held
or rejected firmware transaction does not publish new defaults. The same path
restores Intel defaults after a verified return; actual reverse remains broken.

A separate CHILD_GPU_ENV launch preference is applied before explicit user
configuration. NVIDIA preference uses documented PRIME GLX/Vulkan selectors;
Intel removes NVIDIA-specific selection and selects its PCI renderer. Config
reload keeps this route preference and explicit user settings override it.
This currently covers niri-spawned child processes. Existing application
contexts, D-Bus activation services and clients with explicit device choices
are not migrated by this change. Do not claim full system-wide native selection
or RTX allocation based on environment strings alone. Live client render-node
and buffer ownership checks are still required.

The default-feature compositor build, user config validation, launch-policy
restoration regression and all15 source-series patches pass. Evidence:
validation/manual-native-default-final-build.log, manual-native-launch-test.log,
manual-native-default-config.log and manual-native-default-series.log.
Compositor binary and manifests were installed atomically with prior candidate
backed up under revisions/native-gpu-defaults. Installation record is
boot-test/manual-stack/native-default-installation.json. No running session was
restarted and no switch was triggered. One relog is required to load the code;
no reboot is needed for this compositor change. Kernel GPIO diagnostics remain
source-built/tested but uninstalled. Intel-return I2C error, physical blur/FPS,
real native-client selection and full bidirectional verification remain open.

References used for launch preferences: NVIDIA PRIME Render Offload README,
https://download.nvidia.com/XFree86/Linux-x86_64/550.135/README/primerenderoffload.html
and Mesa environment variables, https://docs.mesa3d.org/envvars.html.


## User requires native RTX default rendering after handoff

The user explicitly requires the system to behave as if booted on RTX4050 when
switching to NVIDIA, including native rendering and graphics load on that GPU.
This is an acceptance requirement, not an optional optimization. Current local
NVIDIA composition/scanout alone does not satisfy it: primary_render_node and
the startup DMA-BUF global still designate Intel, and existing Intel client
buffers use the compatibility CPU bridge. Do not redefine completion around
that interim path. Preserve windows while migrating the compositor default,
Wayland default buffer feedback and new-client allocation preference to the
active GPU, and restore the Intel defaults on a verified reverse handoff.
Validate with actual client render-node/buffer ownership and rendering quality,
not only physical connector state. The CPU bridge is compatibility for foreign
buffers, not the intended default RTX workload path. Physical bidirectional
validation, Intel-return I2C failure and native blur/FPS checks remain open.

A passive MXDS(0) pre/post SWITCH GPIO diagnostic has been implemented in the
board provider without changing transaction errors, uncertainty or holds.
It is guarded by exact board/firmware/native-node matching; no MXDS write or
SMI selector is used. Native W=1 modules compile. KASAN suite passed all89 tests after correcting a scanout test-thread
lifetime race; the initial KASAN failure is preserved in first-failure logs.
Current log: validation/manual-mux-gpio-kasan.log. Not installed yet.
This diagnostic must not be called an Intel-return fix.


## Reverse firmware boundary audit

Existing ACPI MXDS queries DMMP using GGOV and sets it with SGOV. MXDM is a
different mechanism that writes DISM and invokes SMI0x7c; MXID identifies the
PI3DPX8121 mux. The Linux public RM handler forwards an internal switch control
to the physical RM/GSP boundary, where the observed reverse I2C error originates.
The open source examined does not establish whether GPIO changed before a later
I2C failure. Likewise source-link power-down before PRE is a hypothesis, not a
reproduced root cause. No AUX release, alternate SMI command or firmware retry
was added on those assumptions. Source hashes and exact limits are recorded in
validation/reverse-firmware-source-audit.json. Next diagnostic must distinguish
pre/post physical route without interpreting a readback as quiescence or clearing
the held resources. Reverse switching remains unresolved; no new actuation ran.


## Effects share transferred textures, software candidate installed

The effect-copy-sharing compositor compiles, validates the user config, and
passes the real Intel-to-NVIDIA linear/X-tiled pixel probe with an additional
assertion that raw GLES imports reuse the exact transferred local texture ID.
Before output rendering, niri imports mapped window, layer and popup surface
trees through MultiRenderer. Smithay surface-commit caching avoids duplicate
transfers; new commits clear the cached surface import and refresh the raw
GLES mirror. The mirror allows blur/snapshots to sample the same local texture
instead of attempting the rejected foreign EGL import. No effects are disabled.
Physical blur quality and resulting FPS remain unverified.

Niri patch14 and Smithay patch2 package this batch. All14 niri patches verify.
Evidence: validation/manual-effect-copy-build.log, manual-effect-copy-native-test.log,
manual-effect-copy-series.log and manual-effect-copy-config.log. The new
compositor is installed atomically with a backup in revisions/effect-copy-sharing
and runtime hashes updated. Running niri is untouched and requires one relog
before testing this candidate. No kernel/driver change or reboot is needed.
Installation record: boot-test/manual-stack/effect-copy-installation.json.

Intel-return firmware I2C error remains unresolved. Do not claim the manual
milestone complete or ask for a repeated reverse switch against unchanged
firmware behavior. Continue investigating its PRE/SWITCH/AUX sequencing.


## Live quality and real Intel-return failure, 22 November

User confirms Intel return fails, blur is missing and NVIDIA rendering feels
laggy. Candidate client-import-cpu-copy loaded successfully on boot1021311c,
PID28290. The 09:53:35 test settled NVIDIA, confirmed visible retained frame,
kept the same compositor/boot/windows and composed locally on NVIDIA. It did
not receive clean live desktop/input confirmation, so it remains incomplete.
The output mode was configured at165002mHz; no measured rendering FPS exists.
Do not claim the physical panel changed to60Hz from subjective lag alone.

The 09:58:07 Intel command was a genuine reverse transaction2. PREPARE,
NVIDIA QUIESCE and firmware PRE completed, then SWITCH operation13 failed
with ENOTRECOVERABLE and RM0x14 (I2C error). Both this reverse failure and the
older guarded rollback hit that firmware failure. This is not a helper refusal.
Resources stayed held; user rebooted. Current bootb14f54b4 loads the candidate.
Evidence: validation/manual-quality-and-reverse-20261122.

Blur/snapshot helpers reduce the output renderer to raw GLES and directly
import client surfaces. The compatibility flag intentionally rejects Intel
DMA-BUFs there, producing repeated Unsupported pixel layout warnings. Normal
MultiRenderer composition has the CPU transfer path; effects/snapshots bypass
it. Next coherent compositor chunk must share correctly imported destination-
local textures with these paths, preserve per-commit invalidation and exercise
incremental client updates and blur. Lag may also include CPU-copy cost; no
profiling yet attributes an exact share. Reverse firmware error remains
separately unresolved. No new switch was triggered by this audit.


## Real client-buffer corruption reproduced and compatibility fix installed

The user confirmed rendering resumed after yes/Enter but supplied four photos
showing diagonally sheared/corrupt window contents. Previous boot9a24ae2d
completed PRESENT operation9 successfully at 01:41:43. This is a driver handoff
and reported live resume, not an uncorrupted desktop success. Photos and same-
boot journals are in validation/physical-corruption-20261122-0141. Surface EGL
import failures also occurred during live rendering.

A native render-node pixel probe verifies an Intel producer's pixels, imports
its DMA-BUF on NVIDIA, renders it into a fresh local target and reads back.
For a 257x129 ABGR8888 linear producer with pitch1028, destination rows shift
one pixel per row while source pixels are correct. The same NVIDIA target
renders a CPU-memory texture correctly. The failure also reproduces with a
direct NVIDIA DMA-BUF import. This isolates the foreign import path without
switching a panel. Exact proprietary driver internals remain unavailable.

The isolated runtime now opts into a Smithay compatibility patch: NVIDIA GL
contexts reject Intel-exported DMA-BUF texture imports, identified by kernel
fdinfo exporter name. MultiRenderer then imports on Intel and copies through
CPU memory. NVIDIA composition and physical scanout stay local. The CPU path
uses full-image updates to meet ImportMem::update_memory's source-data contract.
Manual snapshot capture now retains MultiRenderer, so reverse preparation does
not bypass foreign-buffer copying by reducing the renderer to raw GLES.

The SAME native test executable fails without the flag and passes with it for
linear and Intel X-tiled buffers. See validation/client-import-comparison.json,
client-import-unmitigated.log, client-import-cpu-copy.log and
cross-gpu-client-cpu-fix-final.log. This tests real hardware/API paths, not mocked
GPUs. The production default-feature niri build and user config validation pass.
All13 niri patches reproduce the source; the pinned Smithay dependency patch
and manifest are in patches-smithay. No stock upstream driver bug is claimed
and no issue/PR was fabricated from this experimental-stack reproduction.

Candidate client-import-cpu-copy is installed atomically with launcher flags,
updated runtime hashes and backups in revisions/client-import-cpu-copy. Kernel,
NVIDIA modules and boot image are unchanged. The running compositor is left
untouched. The user must save work and log out/back in once to load the new
binary and environment; NO reboot is required. Then run switch-test nvidia,
type yes/Enter for a visible retained frame, and confirm the live desktop only
if it has no corruption and pointer/typing work. Only then test intel. The
separate Intel-return I2C failure still needs physical validation/investigation.
There are no verified full uncorrupted bidirectional handoffs yet.

The build hit ENOSPC. Its incremental cache was preserved at
/home/nirusaki/.cache/optimus-research/niri-incremental with the original path
symlinked. The user then explicitly authorized deleting old builds: the unused
niri-upstream/target and two duplicate generated revision initrds were deleted,
about5.4GiB. Current build cache, installed payloads, prior rollback images,
sources and evidence remain. Folder size is now about45GiB with11GiB free on
the partition. See validation/old-build-cleanup.json.


## Visible NVIDIA snapshot reported, live resume still unverified

The user confirms the 20261122-013802 NVIDIA attempt displayed an image but
appeared stuck, then they rebooted. The retained report reached
awaiting-visible-frame-confirmation at transaction1/operation9 with NVIDIA
connected/enabled and Intel disabled. No yes acknowledgement or live-input
confirmation was recorded. This stage deliberately freezes the snapshot until
the operator types yes and Enter. Thus this observation establishes a reported
visible snapshot, not successful live resume or bidirectional handoff. Evidence
is in validation/physical-frame-20261122-013802. Next test must distinguish the
expected confirmation freeze from failure after ACK. The user should type yes
and Enter when the requested desktop image is visible even if the terminal
prompt does not repaint, then verify pointer/typing on the resumed desktop.
The rebooted candidate was already verified loaded on boot9a24ae2d; another
setup reboot is unnecessary. Physical full-handoff successes remain zero.


## Interactive physical test pending, 22 November

Three consecutive goal turns after the final helper installation confirmed
bootd8d7d22b, the bounded-scanout-read candidate loaded and an unbound compositor,
with no switch-test process and no newer report than 20261122-012935-nvidia.json.
Latest collector: validation/manual-live-d8d7d22b-20261121T200712957468Z.json.
No build is pending. The next meaningful evidence requires the user's physical
panel observation during /opt/optimus-manual/bin/switch-test nvidia. No reboot
is required. The goal is blocked pending that interactive result. It is not
complete; neither direction nor failure recovery is physically verified.


## Scanout observation retry loaded in the running session, 22 November

Fresh physical attempt 20261122-012935 on boot8ea10ab6/PID2097 passed NVIDIA
ENABLE and QUERY. PRESENT operation9 failed with EAGAIN before the visual
observation prompt. The coordinator then attempted its rollback: NVIDIA
QUIESCE and firmware PRE succeeded, but the Intel SWITCH failed with RM0x14,
which the driver's status table names NV_ERR_I2C_ERROR. Resources stayed held.
The user's observation is that it returned to Intel with the backlight lit
but the whole image black. This is an operator report, not a verified final
route or restored scanout. The driver's final route is unknown. Evidence:
validation/physical-failure-20261122-present. Do not represent this as recovery.

The scanout observer previously returned EAGAIN immediately on modeset/owner
lock contention. It now retries read-only observations with every lock dropped
between attempts. A single bounded deadline covers commit drain, admission,
real vblank advancement and exact framebuffer/commit revalidation. Synthetic
flip completion still cannot establish scanout. No firmware actuation was
changed, and this does not establish that the separate I2C failure is fixed.
All89 KASAN/lockdep component tests pass, including real modeset-lock contention
that is later released, permanent contention expiry and the existing stale
commit/synthetic flip rejection. Native W=1 module build passes. See
validation/manual-scanout-retry-kasan-manifest.json and associated logs.

The interactive helper now saves a read-only failure snapshot before exit:
connector/backlight/fbdev state, boot and compositor identity, status, output
mapping, rendering mapping and matching kernel stage logs (or their collection
error). This preserves failed scanout state before a reboot. The capture path
was exercised as nirusaki against the actual unbound live compositor without
any switch/confirmation request. See validation/manual-failure-capture-live.json
and boot-test/manual-stack/failure-diagnostics-installation.json. Both runtime
helper copies and hashes were updated atomically. Kernel candidate unchanged.

Candidate bounded-scanout-read is installed with a verified extracted initrd.
The current bootd8d7d22b had an unbound compositor, no control-device users and
zero control-module users. Only the two idle coordinator modules were removed
and reloaded, without force and without touching NVIDIA/i915 or firmware.
The post-load collector verifies all candidate module identities with the
SAME boot and compositorPID1598. No GPU switch was triggered. Another reboot
or relog is NOT needed for this candidate. See idle-coordinator-reload.json,
scanout-read-retry-installation.json in boot-test/manual-stack, and
validation/manual-live-d8d7d22b-20261121T200449Z.json.

The next interactive test is /opt/optimus-manual/bin/switch-test nvidia.
Only try intel after NVIDIA visibility and live-input checks pass. Physical
successes remain zero; both directions and failure recovery remain unverified.


## Newest physical failure and bounded route reads, 22 November

The newer user test at 01:16:38 on bootc5891ff1/PID30782 used the connector-probe
fix. NVIDIA ENABLE operation7 now succeeds. QUERY operation8 then returns
-EAGAIN, as does the recovery route read operation9. The transaction is held
before PRESENT. This supersedes the preceding ENABLE-timeout checkpoint.
The user reports pitch black on the latest attempt and a visible frame in an
earlier attempt. Neither is a verified physical handoff. Evidence is preserved
in validation/physical-failure-20261122-query, including same-boot journal logs.

The source has several legitimate EAGAIN read paths, including modeset/master/
driver lock contention and unavailable firmware route information. The journal
does not distinguish them, so transient contention remains a hypothesis.
Previously one such read immediately failed the transaction. A bounded,
read-only route helper now retries EAGAIN for at most three seconds, releasing
all locks between reads. It never retries firmware actuation, never accepts an
unknown route, preserves output on failure, and stops on revocation/identity
errors. The board provider uses it for PREPARE/VERIFY_ROUTE/QUERY and the
presentation route checks. Persistent unreadability still retains resources.

All89 component tests pass with KASAN and PROVE_LOCKING. Added assertions cover
transient read failures, deadline exhaustion, unchanged output on failure,
identity mismatch and invalid deadlines. The driver route reader is doubled
in these assertions; this is retry-contract evidence, not firmware evidence.
Native modules link with W=1. See validation/manual-query-retry-kasan-manifest.json,
manual-query-retry-kasan.log and manual-query-retry-module-build.log.

Candidate bounded-route-read is installed on disk. Only drm_handoff and
its control module and the test initramfs changed. Kernel image, NVIDIA driver,
niri and normal boot entry are unchanged. Image extraction verified all six
handoff modules, firmware and i915/vfat/ntfs3 prerequisites. Backups are under
boot-test/manual-stack/revisions/bounded-route-read. Installation record:
boot-test/manual-stack/route-read-retry-installation.json.

Current live bootf1271334/PID2155 was verified before this module installation
and still runs the preceding module identities. No loaded module was replaced,
no switch was triggered, and the compositor was not restarted. The user must
save work and reboot into Arch Linux - Optimus manual test (7.3.4-optimus-manual),
then run /opt/optimus-manual/bin/switch-test nvidia interactively. Only attempt
intel after NVIDIA frame and live-input confirmation succeeds. Physical success
count remains zero; both directions and recovery remain unverified.


Audited 16 November 2026. Active implementation goal belongs to this chat.
Workspace: `/mnt/files/optimus-research`.

## Latest pitch-black failure traced to detection path, 22 November

The user clarified the sequence: the latest attempt was pitch black, while
an earlier attempt showed a frame with the panel on. Preserve that distinction
instead of treating both attempts as the same black-screen failure. The older
frame-stage attempt still lacks accepted desktop/input confirmation; it is not
a verified successful handoff. See operator-clarification.json in
validation/physical-failure-20261122-enable.

The revised stack was physically tried on boot62a7183b, niriPID1635. The kernel
completed PRE, SWITCH, verified the NVIDIA route and completed POST, then held
at ENABLE operation7 with error-131 after its three-second retry deadline.
No presentation ticket was reached. The later Intel command was rejected
because that transaction was held. Its pre-command sysfs snapshot shows both
panel CRTCs disabled. The user subsequently rebooted into current bootc5891ff1,
which successfully loads the revised driver/module identities and niri build.
The old reboot blocker is resolved, superseding the historical audit below.

A missing connector-detection caller was identified. NVIDIA fbdev used to
cause a connector probe during hotplug, but it is now disabled intentionally.
niri's manual path suppressed ordinary connector scans, while the pinned
link callback waited for nv_detected_encoder. Repeated hotplug notifications
therefore did not advance enable. niri now forces a probe of the specific
NVIDIA panel only while the kernel reports unfinished DMUX_ENABLE and a
verified NVIDIA route. It does not run the ordinary scanner or recreate the
logical Output. Probe errors remain retryable until the kernel's deadline.
This fixes the missing caller; physical success remains to be verified.

The compositor-only change compiled with default features, passed user config
validation and was packaged as immutable niri patch12. All12 patches reproduce
the current source. No kernel, driver or boot image changed in this fix, so
no kernel rebuild or repeated kernel suite was required. Prior89 component
results remain the evidence for the unchanged kernel/driver candidate.
See validation/manual-connector-probe-niri-build.log and
manual-connector-probe-series.log.

The new compositor is installed at /opt/optimus-manual/bin/niri with updated
runtime hashes. The existing compositor was not killed or replaced in memory.
Save work and log out/back in to load this fix. Another reboot is unnecessary
because the matching kernel/modules are already running. Then retry
/opt/optimus-manual/bin/switch-test nvidia. See
boot-test/manual-stack/connector-probe-installation.json. The native same-boot
collector ran before this executable update and confirmed the revised kernel
stack, normal firmware hashes, and an unbound live coordinator on bootc5891ff1.
No new switch was triggered by this debugging turn. Physical success count
remains zero; automatic policy remains deferred.

## External hardware-test blocker audit, 22 November

The revised candidate was installed and announced ready, the next goal turn
observed the old boot while completing the read-only collector, and this
subsequent goal turn again confirms boot1977ca45/PID1492 unchanged with no new
test evidence. The same required external action has persisted across these
three goal turns. The installed revised kernel payload cannot be physically
validated while its predecessor remains loaded. No build is still running.
No justified independent source change remains before the next real hardware
observation; speculative changes would alter the candidate before testing it.

The goal is blocked pending the user's reboot into the updated Optimus manual
test entry and interactive physical test. This is not completion or a pause.
Resume after the reboot and run observe-live.py to verify fresh loaded module
and compositor identities before analyzing new switch evidence. The next test
command remains /opt/optimus-manual/bin/switch-test nvidia. Both successful
physical directions and actual recovery/window/input evidence remain required.

## Read-only boot observer ready, 22 November

boot-test/manual-stack/observe-live.py now captures fresh same-boot loaded
module identities, executable identity, read-only niri status/topology,
backlight and connector state, firmware table hashes and transaction logs.
It performs no modeset or switch ioctl and never claims physical success.

The actual first observer run reports the previous boot1977ca45 still live.
The revised NVIDIA DRM/coordinator/control module IDs and compositor hash do
not match the loaded versions; NVIDIA fbdev is still enabled. Firmware tables
match and the existing compositor reports unbound. The candidate-loaded check
correctly fails. No fresh physical result exists. See
validation/manual-live-1977ca45-20261121T193058Z.json. The installed revised
candidate is unchanged. Hardware testing still depends on the user rebooting
into that candidate; do not relaunch a physical switch against this old stack.

## Failed physical test and revised recovery candidate, 22 November

The first real NVIDIA attempt reached the kernel presentation-observation
stage on boot 6d8e43b46ee54739a7a6c4eaae3fffce, PID31673. The user reports a
black or corrupted internal panel. No positive visibility or input confirmation
was recorded. Count this as one failed physical attempt and zero successful
handoffs. Evidence is preserved in validation/physical-failure-20261122 and the
original ~/.local/state/optimus-manual/20261122-002920-nvidia.json. It is not an
upstream reproduction: this used our experimental handoff implementation.

The old kernel journal shows NVIDIA fbdev initializing during the handoff.
The ordinary NVIDIA state-publication path did not check handoff borrowers.
Patch31 now holds the existing private mutex while checking borrowers and
publishing ordinary DRM state, rejecting publication during a handoff. The
new test boot entry also explicitly uses nvidia_drm.fbdev=0. This closes an
identified competing-publication gap; it does NOT prove the cause of the
black panel. All 31 immutable NVIDIA patches reproduce all 64 changed files.

Recovery now distinguishes missing/rejected visibility from uncertain driver
work. The observer launches no hardware work. After ENOMSG, the provider
freshly verifies the exact completed scanout and physical route before
returning EIO for the core's single guarded rollback. Any failed fresh check
or unresolved firmware operation still holds resources. Restored-source
presentation needs a new physical confirmation. Independent reset recovery
for uncertain firmware work remains absent.

niri now accepts replacement observation tickets during rollback. Confirm and
reject IPC require both transaction and operation IDs, preventing a late
answer from confirming a different frame in the same transaction. The helper
prints instructions before capture/freeze, attempts source recovery after
missing visibility, and records source recovery separately with exit2 and no
successful-handoff claim. It records backlight, connector and fbdev state
before/presentation/after. This remains unverified on real rollback hardware.

The revised kernel suite passes all 89 cases with clean KASAN/lockdep output.
The ordinary-publication case uses the actual helper and DRM state swap.
The first new suite run exposed a pre-existing test fault: a route mutation
was injected by route-read count and depended on wound/wait retry count.
That injection now targets the actual publication boundary. The corrected
suite passes. Negative observation, stale-ticket checks, C32/64 ABI checks,
new niri default build, and IPC wire/CLI encodings pass. The helper's report
classification was separately tested with its run callback replaced, with
no hardware claim. See manual-visible-recovery-kasan-manifest.json,
manual-recovery-ipc-wire.log and manual-helper-outcomes.json in validation.

Revised NVIDIA DRM, coordinator/control modules, compositor, helper and
initramfs are installed atomically. The installed artifact checks pass.
The running kernel still has the PREVIOUS module text and compositor mapped;
none were unloaded or killed. The helper correctly rejects this older loaded
stack. A reboot into the SAME Optimus manual test entry is required before
trying the revised candidate. Normal boot defaults were not changed.
See boot-test/manual-stack/visible-recovery-installation.json and
validation/manual-visible-recovery-readiness.json.

Next commands, after the revised test boot and niri login:
  /opt/optimus-manual/bin/switch-test nvidia
If NVIDIA succeeds, test the return route:
  /opt/optimus-manual/bin/switch-test intel
If the requested image remains black, wait for the 20-second observation
period and guarded recovery attempt. Confirm the source only when its desktop
is actually visible. Do not describe this software-tested recovery as proven
physical recovery. Both physical directions, input/window continuity and
failure recovery are still required for completion. Automatic policy remains
deferred and the full goal remains active.

## Standard niri command replacement, 22 November

The user booted 7.3.4-optimus-manual but the live compositor was still the
packaged niri binary, PID 1540. The physical-test helper correctly rejected
its hash before attempting any handoff. All staged kernel/coordinator module
and i915 build-ID checks pass on this new test boot.

At the user's explicit request, /usr/bin/niri now dispatches to
/opt/optimus-manual/bin/niri on this test kernel with the matching isolated
NVIDIA library and GBM environment. On normal kernels it executes the original
packaged binary, backed up at /opt/optimus-manual/backup/niri.packaged.
The replacement is atomic. Both panel-switch CLI requests and the user's
niri config validate through the standard command. The existing compositor
was not killed or replaced in memory: save work and log out/back in to load
the new binary. Another reboot is unnecessary because the test kernel is
already running. See boot-test/manual-stack/niri-command-replacement.json.
This replacement does not establish a physical switch. The user's paused
goal remains paused; this turn addressed only the requested executable fix.

## Installed first physical-test candidate, 22 November

The versioned manual test stack is installed and passes final installed-copy
checks. The user can now reboot for the first experimental physical test.
This is readiness to attempt the hardware test, not proof that switching
works. Physical handoffs remain zero. The goal remains active.

GRUB entry: Arch Linux - Optimus manual test (7.3.4-optimus-manual).
Login session: Niri (Optimus manual test).
Commands in that session:
  /opt/optimus-manual/bin/switch-test nvidia
  /opt/optimus-manual/bin/switch-test intel

The helper polls the actual kernel/compositor transaction, requires an
explicit visible-frame confirmation within 20 seconds, then asks the user
to test live input. It records the same boot and compositor process, window
IDs, final route and rendering topology under ~/.local/state/optimus-manual/.
No command was sent to the running desktop. A held or unconfirmed transaction
is not counted as success. Both physical directions and failure recovery
remain unverified. Do not mark this goal complete before that evidence exists.

Installed artifacts:
- /boot/optimus-manual kernel and verified initramfs;
- /usr/lib/modules/7.3.4-optimus-manual, complete stripped/signed module tree;
- /opt/optimus-manual, compiled niri, test helper and isolated NVIDIA runtime;
- /usr/share/wayland-sessions/niri-optimus-manual.desktop;
- /boot/grub/optimus-manual.cfg, sourced by the existing custom.cfg.
The normal boot default was not changed, and no reboot was performed.

The signed Arch NVIDIA 620.70.06 userspace package downloaded completely and
passed pacman-key verification. Only the missing versioned firmware directory
/usr/lib/firmware/nvidia/620.70.06 was added to system firmware. System graphics
libraries remain 620.73.04; the test session selects its isolated 620.70.06
libraries and GBM backend. The launcher checks kernel release, all six loaded
handoff module build IDs, i915 build ID, vblank and compositor binary hash.
It correctly refuses the current stock kernel.

The first image verifier failed because --cpio excluded compressed modules in
the early CPIO archive. The modules were present. It now extracts both CPIOs.
The initial image also lacked pinned NVIDIA firmware removed by the package
upgrade. That image was preserved as initramfs-without-pinned-firmware.img.
The rebuilt image passes all six module hashes, i915/vfat/ntfs3 versions and
all four firmware hashes. Its hash is
 a4fdf53be8894dc3f42a3259dc01e3395aa3ee79c3e7bb070fe2dea5247ca4c9.
See boot-test/manual-stack/boot-verification.json and installation.json,
validation/manual-installed-readiness.json, manual-boot-install.log and
manual-runtime-stage.log. User config validation and both GRUB syntax checks
passed. Secure Boot was observed disabled. Ten niri patches reproduce the
current source; see validation/manual-niri-patch-series.log.

The live machine has changed since the diagnostic pairing evidence. It now
runs stock kernel 7.3.5-arch1-1, boot a7a7f015-8fe1-41da-a03e-38ce67457a42,
with NVIDIA 620.73.04. The older same-boot pairing result is historical only.
The isolated 620.70.06 NVML predictably rejects this stock driver's version;
that check does not establish test-runtime success on the new kernel.
After reboot, first verify the new kernel/module identities and use fresh
same-boot hardware observations. Do not reuse the old boot's route evidence.

Known candidate limits: a single normal-orientation internal output and no
DRM leases are required initially; scanning on paired GPUs is deferred while
bound. No native independent reset proof exists for an unresolved firmware
operation. The helper preserves and reports held state rather than inventing
recovery or physical presentation. Automatic policy remains deferred.

## Connected niri path and final stack staging, 21 November

The full manual-test kernel build completed successfully in session 21012.
Registry patch14 and patch15 were then applied and incrementally built.
Patch15 provides a DRM-core wrapper around mode conversion, because the
external control module's first real module link found that
`drm_mode_convert_umode` is not exported. Aggregate object compilation had
not exposed that link error. The corrected coordinator/control modules link.
The consolidated KASAN/lockdep suite now passes 88 cases with clean kernel
diagnostics, including real mode conversion rejection and the three control
cases. See validation/manual-native-mode-final-kasan-manifest.json.

niri now compiles the transport and connects manual IPC commands through
src/backend/tty/panel_handoff.rs. The path locates the original Intel and
NVIDIA files, binds the verified panel, allocates two full-frame CPU-visible
buffers, renders the desktop into both, publishes a blocking source snapshot,
then submits the paired kernel transaction. Ordinary panel KMS submissions,
gamma and VRR updates are excluded while it is frozen. Presentation exposes
an exact confirmation ticket and adopts the reserved image into the existing
Wayland Output. After settled status the destination compositor is created or
reset against that same Output, and normal redraw resumes. The original
logical output, its IPC id, windows and input objects are retained.

Commands in the built CLI are panel-switch, panel-switch-status,
panel-switch-confirm and panel-switch-unbind. These are experimental source
paths and have NOT run on display hardware. Initial testing currently requires
a single normal-orientation internal output and no DRM leases. GPU hotplug
scans on the paired devices are deferred while the manual binding lives.
Unbind requires a settled Intel route. Firmware uncertainty still has no
native independent reset proof. A first observation timeout holds resources.
No reboot or physical switching is ready to recommend yet.

The no-default-features niri binary links, the default-features binary also
builds, the IPC wire test passes and all five CLI request encodings were
checked using --print-request without sending requests to the live session.
See validation/manual-niri-connected-final-build.log,
manual-niri-default-build.log, manual-niri-ipc-wire.log and manual-niri-cli.json.
A lock/off event during a frozen handoff scrubs the retained buffers and
cancels confirmation instead of retaining an unlocked desktop image.
The latest lock/IPC changes have been included in the final default build.

Stack staging remains active in execution session 47212, Python PID464390.
The matched NVIDIA modules built successfully. The six coordinator modules
now link. Complete kernel module installation is running into
boot-test/manual-stack/module-root with debug stripping, signing and zstd
compression. Collect the existing session, do not restart it just for taking
time. Its runner log is validation/manual-stack-final-build.log; the live
install log is validation/manual-stack-kernel-stage.log. Previous coordinator
link errors in older logs are superseded by its latest successful link.
prepare-boot.py is written and syntax checked but has not created the image.

Arch removed the pinned NVIDIA source package during its update. The 31
existing-file preimages were downloaded from the exact recorded official
620.70.06 tag and accepted only after matching the pre-existing SHA-256
manifest. All 30 immutable patches reproduce all 64 current files. The new
cache is nvidia-source-baseline/620.70.06. Installed sources are unchanged.

A further live prerequisite was found: nvidia-utils is now 620.73.04-1,
while the loaded and patched kernel drivers are 620.70.06. A matching signed
Arch archive userspace package is downloading in session25267. It has NOT
finished or passed signature verification yet. Do not extract or use a
partial package. The plan is an isolated test runtime rather than replacing
system graphics libraries. The user asks to be notified when reboot is ready
and given exact physical verification commands. Physical handoffs remain zero.

## Native binding and presentation handshake, 21 November

The control module now has BIND, OBSERVE, ACK and UNBIND ioctls in addition
to SUBMIT and STATUS. BIND resolves only published primary DRM files, enters
both unplug scopes, looks up the supplied connectors/CRTCs/framebuffers,
creates the paired master owner and calls the captured PHN16 provider binder.
The provider checks the board, firmware tables and initial integrated route.
Successful native binding retains both original file identities. It does not
switch hardware. UNBIND preserves registration on a busy or held provider.

PRESENT and restored-source ABORT expose an exact transaction/operation/
generation/stage/route ticket. The compositor must adopt the KMS binding and
an explicit manual physical-panel observation must confirm the frame before
ACK. ACK cannot infer visibility from ioctl success or vblank. Stale tickets,
wrong original files and missing confirmation flags are rejected. A 30-second
observation timeout retains transaction pins as HELD. After a successful
callback the provider rechecks the exact enabled scanout and physical route.
Ordinary compositor KMS submissions must remain frozen until STATUS settles.

The coordinator and control aggregates compile with W=1. C ABI assertions
pass for native and 32-bit layouts. Three new actual-control-source KUnit
cases compile with W=1, covering malformed binding, non-DRM file rejection
and ticket/file identity checks. They have NOT executed yet: the runner now
refuses to patch shared kernel inputs while the live full build is active.
The first compile caught the new kernel's typed VMA flags in the test setup;
it was corrected to EMPTY_VMA_FLAGS. See validation/manual-native-complete-x86.log,
manual-native-kunit-compile.log and manual-native-kunit-deferred.log.

niri-upstream/src/backend/manual_handoff.rs adds the matching Rust transport.
It duplicates supplied master files instead of reopening GPU nodes. Its two
standalone tests pass: shared ioctl/layout assertions and ENOTTY cleanup
without closing the caller's files. It is not yet wired into backend/mod.rs
or the live Tty event loop. No niri KMS adoption behavior has been validated.
See validation/manual-niri-transport.log. Package the niri patch only after
its caller integration settles.

Native reset recovery is still absent. A failed/uncertain firmware operation
continues to hold resources rather than claiming reset success. The chosen
firmware sequence remains unverified on hardware. The full kernel build is
still make PID 40953 / execution session 21012, with active compiler output.
Do not restart it or apply queued registry patch14 until it finishes. Then
run the consolidated KUnit suite and boot-test/manual-stack/build-stack.py.

The user asked to be told when manual switching is ready and given the exact
commands to test both GPU directions. There is no working switch command
yet. Supply real commands only once the niri caller and test stack are ready.
Physical handoffs remain at zero.

## Manual control interface and stack build, 21 November

An experimental misc control module now exposes SUBMIT and STATUS ioctls.
The platform integration registers the verified provider and its two original
DRM master files. Each ioctl authenticates that exact file pair before using
its DRM private data. SUBMIT looks up CRTCs and framebuffer references on
the two devices, converts the modes and calls the provider. STATUS preserves
the last transaction result without triggering an observation timeout.

Unregister blocks new requests, refuses busy or held providers, and drops
final file and transaction references outside the control mutex. The x86
control aggregate compiled with W=1. Native and 32-bit userspace compilation
checks verify ioctl sizes and field offsets. See
validation/manual-control-checked-x86.log and validation/manual-control-abi.log.
Runtime ioctl validation still requires the patched kernel.

The full kernel build remains active in execution session 21012. The
boot-test/manual-stack/build-stack.py script will build matching NVIDIA,
coordinator and control modules, stage the complete module tree and record
the kernel/module hashes and build IDs. Its syntax and refusal to stage
during a live kernel build were checked. Collect the existing build handle
before starting another make against manual-kernel.

Platform registration and the niri request adapter must still connect the
verified provider to this interface. The control module has yet to be
loaded. Physical handoffs remain at zero.

## Source restoration before firmware admission, 21 November

The provider now restores the exact disabled source when a transaction
fails locally before firmware PRE is accepted. It uses the reserved source
framebuffer and mode through the driver's guarded atomic commit, rechecks
the panel identity and original route, and waits for completion and vblank
progress before the platform's recovery-presentation callback. Accepted
PRE stays recorded for the rest of the transaction so abort cannot treat
later firmware effects as an untouched source.

The x86 coordinator aggregate linked. All 84 component cases pass with
clean KASAN/lockdep diagnostics. The added restoration assertions exercise
the real DRM reservation/admission and commit allocation with the Intel
publication boundary double. Missing PSR proof and a stale disabled commit
are rejected. The first run found missing wound/wait retry handling in
the new test; the corrected test backs off before releasing locks. The
production restore caller already implemented that retry.
See validation/manual-source-restore-final-kasan-manifest.json.

Full kernel build session 21012 remains active. The matching driver module
build and manual-test boot staging depend on its completion. The abort
presentation callback, hardware reset callback, and live userspace/niri
entry points remain required. Physical handoffs remain at zero.

## Manual-switching kernel and recovery batch in progress, 21 November

This execution process now runs as root. The pairing diagnostic remains
the active 7.3.4 boot. Its saved same-boot pairing result is valid for this
boot, and the immediate milestone remains bidirectional manual switching
without restarting niri.

The full patched kernel and module build is running in
kernel-handoff/build-cache/manual-kernel with release 7.3.4-optimus-manual.
The separate release is needed to stage the matching complete module tree.
Its log is validation/manual-kernel-build.log. The live execution session
handle is 21012. Check that handle or actual make processes before retrying
the build. Kernel and drivers have yet to be installed or booted.

The Acer provider now retains the platform callback module and data and
exposes the disabled and enabled commit references to abort and reset
callbacks. A reset retirement entry point invalidates the group, asks the
platform callback to prove quiescence and an integrated route, then releases
Intel AUX and the held transaction resources. Failure preserves the hold.
A retired group remains disabled and requires fresh registration.
The platform reset implementation and lifecycle callers remain required.

The coordinator aggregate compiles with W=1. All 84 existing kernel
component cases pass under KASAN/lockdep. Those cases cover the transaction
core and driver boundaries. The Acer reset callback still requires
runtime integration and hardware proof. See
validation/manual-provider-recovery-final-kasan-manifest.json.

NVIDIA vblank is disabled in the currently loaded diagnostic module.
The manual test setup needs vblank enabled to run the destination scanout
prerequisite. Provider registration, real abort/reset and presentation
callbacks, the userspace interface and niri integration remain unfinished.
Physical handoffs remain at zero.

## Same-boot panel pairing checkpoint passed, 21 November

The privileged observer reports same_boot_pairing_candidate for boot
7966c192-577f-4d83-ac4a-0f9196e87800. All 12 recorded checks passed.
The four required loaded driver build IDs match the frozen image. The
journal ties NVIDIA display 0x2000 to ACPI 0x8000a450 and live eDP-2
object 846. Intel card1-eDP-1 matches DD1F. All three live firmware-table
hashes match the saved tables. The current route is integrated.

Evidence is validation/panel-pairing-boot-observation.json, SHA-256
16c5fe53c7f5537f01a89e490adb789feb8bc82dd8263d9620f759b5678519f3.

This closes the diagnostic pairing checkpoint for this boot. The loaded
V3 diagnostic modules contain discovery support. The newer coordinator,
driver handoff APIs and niri switching integration still need deployment
and runtime validation. Manual switching without restarting niri remains
the immediate objective. Physical handoffs remain at zero.

## Pairing diagnostic loaded successfully, 21 November

Boot 7966c192-577f-4d83-ac4a-0f9196e87800 runs the pinned 7.3.4 kernel
with all four expected NVIDIA module build IDs. The live kernel records
display 0x2000 mapped to ACPI 0x8000a450 and attached to NVIDIA eDP-2,
connector object 846, on the integrated route. The current Intel eDP
connector matches the expected firmware node. These records are retained
in validation/panel-pairing-live-identity.log.

The initial privileged observer failed because its journalctl boot selector
used a hyphenated UUID. The observer now uses the compact journal boot ID
and records stderr on failure. A subsequent unprivileged run passes the
journal, mapping, attachment and connector checks. Reading the live ACPI
tables still requires the user's privileged terminal. Rerun the observer
there to finish the table hash check. No reboot is needed for this check.
See validation/panel-pairing-assistant-observation.json.

## Diagnostic boot emergency mode, 21 November

The user attempted the staged pairing boot and returned through the normal
7.3.5 kernel. The previous boot journal reports missing kernel modules and
unknown vfat and ntfs3 filesystem types. The old 7.3.4 root module directory
was removed by the system update. The installer had checked the frozen
kernel and initramfs but missed this post-root dependency.

The saved staging directory contains 6603 files including matching vfat,
ntfs3 and the diagnostic NVIDIA modules. repair-modules.py validates the
saved tree and installs that absent version directory from the normal
administrator terminal. install-entry.py now rejects installation when
the matching root module directory is absent. The repair is prepared
but has yet to be run with privilege. See
validation/panel-pairing-emergency-mounts.log. Physical switching remains
unverified.

## Active delivery workflow, 21 November

The user requested larger implementation batches and lower token overhead.
The active chunks are kernel handoff/recovery, interface and niri integration,
physical validation of manual switching. Automatic policy design follows
verified manual switching without restarting niri. The
chunk definitions and validation boundaries are recorded in
upstream-implementation-plan.md. AGENTS.md records the execution rules.

Resume with chunk 1. Its open production paths include presentation
confirmation, abort and reset recovery, suspend/unbind invalidation and
provider lifecycle integration. The existing 84-case component checkpoint
remains the latest recorded kernel result. No new code validation was
run for this workflow-only update. The diagnostic boot still requires
administrator access, and physical handoffs remain at zero.

## Destination vblank prerequisite, 20 November

Before the platform presentation callback, the Acer provider now waits
for the destination CRTC's vblank sequence to advance. It checks that the
exact completed enable commit is still active on the reserved eDP connector
and primary framebuffer on both sides of the wait. It holds a vblank
reference through the wait, drops DRM modeset and authority locks while
waiting, and checks the live physical route afterward. A driver or CRTC
without vblank support cannot satisfy this prerequisite.

The x86 coordinator aggregate linked with W=1. All 84 KUnit cases passed
with clean KASAN/lockdep diagnostics. The new case uses a real DRM vblank
queue with a simulated CRTC. A completed flip and software cleanup alone
still time out, and an unrelated commit is rejected.
See `validation/dmux-scanout-vblank-kasan-manifest.json`.

Vblank establishes scanout progress, with a separate platform callback
still needed to confirm the expected image. Abort, reset recovery, live
registration, and niri integration remain open. Physical handoffs remain
at zero.

## Guarded PRE and POST in the Acer provider, 20 November

Linux patch 13 and NVIDIA patch 30 expose the firmware phases through
the reserved DRM endpoint. Both phases check the exact completed source
disable, Intel PSR exit when applicable, an idle destination CRTC,
both DRM authorities and the live NVIDIA panel identity. PRE requires
the source route and takes the Intel AUX reservation. POST requires the
target route and an existing reservation. An unresolved phase preserves
the RM status and holds the route and transaction for recovery.

The Acer provider now uses the order source drain, PRE, switch, route
verification, POST, then enable. This keeps both scanout paths idle
through the firmware phases and defers opening Intel AUX until it can
enable the integrated destination. That ordering is an implementation
choice for the blanking path and still requires laptop validation.
The provider requires platform callbacks for presentation and abort.

The x86 registry and NVIDIA driver objects compiled and the coordinator
aggregate linked. All 83 component cases passed under KASAN/lockdep.
The simulated phase checks cover an active destination, wrong routes,
a missing AUX reservation, and successful guarded PRE and POST dispatch.
See `validation/dmux-firmware-phases-final-kasan-manifest.json` and
`validation/dmux-firmware-phases-x86.log`. No firmware phase was executed
on hardware and physical handoffs remain at zero.

## NVIDIA PRE and POST result transport, 20 November

NVIDIA patch 29 adds an RFC8 kernel-only PRE/POST path for the blanking
plan. It uses the documented self-refresh skip bit for each phase.
NVKMS checks the initialized panel identity and physical route under its
lock. It closes NVIDIA software AUX before dispatch and treats any RM
error after dispatch as unresolved. An unresolved result preserves the
raw status, keeps AUX closed and rejects another phase. The existing
legacy calls retain the default self-refresh policy.

NVKMS linked with existing unused-variable warnings, and the x86
NVIDIA DRM and OS wrapper objects compiled. Host tests exercise both
directions, the PRE and POST flag encodings, timeout, and AUX state
under a simulated RM boundary. The verifier reproduced all 64 files
through patch 29. See `validation/nvidia-blanking-phase-final-host.log`.

The paired DRM endpoint still needs to expose the phase calls under
source/destination admission. The firmware flag definitions establish
what the code requests. They do not establish the panel power,
backlight and link timing required by the captured Acer firmware.
The phase operations and physical handoffs remain unexecuted.

## PHN16-71 transaction provider, 20 November

An internal provider now owns one verified PHN16-71 panel binding and
one transaction group. Submitted requests copy their modes and retain
both framebuffers. The provider acquires real driver reservations and
wires source disable and drain, guarded MUX submission, route verification,
Intel AUX release on return, and destination enable retry to the existing
transaction worker. The provider retains both connector references and
refuses another registration for this panel. Group destruction checks
that no transaction is active and that Intel AUX can be relinquished.

This is a blanking provider adapter with mandatory platform callbacks for
PRE, POST, first-frame confirmation and abort. Hardware integration must
supply and validate these callbacks and the chosen QUIESCE-before-PRE order.
Recovery currently preserves held state and pins until independent reset
support is wired. The adapter is callable in kernel code. The running
system does not register a provider or expose a compositor interface.

The x86 coordinator aggregate object linked with W=1. The UML suite
passed all 83 component cases with clean KASAN/lockdep diagnostics. A
regression test verifies that a provider can deny idle group destruction
and remain usable for the next transaction. UML does not instantiate
the Acer provider against real ACPI or either physical GPU. See
`validation/dmux-phn16-provider-kasan-manifest.json` and
`validation/dmux-phn16-provider-final-x86.log`. Physical handoffs remain
at zero.

## Acer PHN16-71 panel binding, 20 November

The coordinator now has a read-only binding function for the captured
Acer Predator PHN16-71 V1.20 firmware. It checks DMI and the captured
DSDT and two SSDT digests. SSDT numbering can vary. It then checks the
live GPU ACPI companions, Intel eDP's DD1F node, and the NVIDIA LCD0
address. The reserved NVIDIA display must report that same address and
the initial integrated route. Only then does the caller receive the
binding for its persistent panel route. The caller holds both registered
connectors alive and serializes use of the route.

The x86 binding and coordinator objects compiled with W=1. All three
profile digests and lengths match the saved AML. All 82 UML component
tests passed with clean KASAN/lockdep diagnostics. UML builds the
unsupported-platform branch of the binding function. The real ACPI
checks have yet to run in the diagnostic boot. See
`validation/dmux-phn16-binding-x86.log` and
`validation/dmux-phn16-binding-kasan-manifest.json`.

The platform provider still needs to register and own this binding and
drive the firmware, scanout and presentation stages. The live observer
again reports that the installed driver build IDs differ from the
diagnostic image. Physical handoffs remain at zero.

## Panel identity checks at handoff, 20 November

Linux patch 12 adds an endpoint observation that returns the native ACPI
ID and known route together. NVIDIA patch 28 publishes this callback for
the reserved and attached display, under the existing driver lifetime and
connection locks. The coordinator compares it with the platform's expected
ACPI ID before any MUX request, before reopening Intel AUX and before
enabling the destination. A missing or mismatched identity stops admission.
The read-only validation entry point lets a provider check the same binding
before it submits a transaction.

The x86 registry, NVIDIA DRM and coordinator objects compiled. All 82
component cases passed under KASAN/lockdep. The kernel test supplies a
mismatched ACPI ID from a simulated NVIDIA endpoint and verifies that
the MUX call fails before reserving Intel AUX. The registry verifier
round-tripped Linux patches and the NVIDIA verifier reproduced all 63
tracked files through patch 28. See
`validation/dmux-endpoint-panel-identity-kasan-manifest.json`.

A platform provider must still establish the Intel ACPI node and the
board-specific relation to NVIDIA's ACPI ID, then hold the verified pair
across handoffs. The current code validates the live NVIDIA observation
against that provider-supplied expectation. Same-boot physical pairing,
a registered platform provider and first-frame validation remain open.
Physical handoffs remain at zero.

## Firmware identity for the attached NVIDIA display, 20 November

NVIDIA patch 27 carries the validated native ACPI mapping through
successful display MUX initialization. The ID is stored per NVKMS display
and is cleared before initialization. The RFC7 kernel-only query returns
that ID with the existing MUX information. The DRM attachment diagnostic
reports it together with the live display and connector object. The
userspace NVKMS query layout is unchanged.

The NVKMS binary linked with an unused-variable warning in the existing
code. The x86 DRM and modeset wrapper objects compiled. Host tests passed
for the mapping and its transport failures, the RFC7 ABI guard, and
ACPI ID propagation. All 82 component cases passed under KASAN/lockdep.
See `validation/nvidia-panel-identity-host.log` and
`validation/dmux-panel-identity-kasan-manifest.json`.

The platform provider still needs to consume the identity when binding
the live NVIDIA endpoint to the Intel firmware node. The running boot
does not include the diagnostic modules. Intel's DD1F is visible live,
and NVIDIA's attachment with its initialized ACPI mapping still needs
to be observed in the same boot. Physical handoffs remain at zero.

## Destination enable retry and lifetime, 20 November

The transaction worker can retry destination enable with the same pins
and operation ticket. It releases modeset locks between attempts, checks
transaction invalidation before retry, and waits for the submitted DRM
commit's cleanup and hardware completion. The provider retains the commit
for presentation or independent recovery. Failure or timeout after possible
link activity holds the transaction and marks the panel route uncertain.
The retry interval is 20 ms and the provider supplies its wait budget.
Driver calls and lock backoff may exceed that budget.

NVIDIA patch 26 preserves pending or unresolved link work across later
atomic check errors. It preserves DRM wound/wait backoff semantics.
The real NVIDIA and coordinator x86 objects compiled. All 82 component
tests passed under KASAN/lockdep. The new case runs the retry on a real
transaction workqueue with simulated pending detection and proves that
timeout keeps the pins until the simulated reset provider authorizes
release. See `validation/dmux-enable-probe-kasan-manifest.json`.

The helper relies on the normal DRM connector reprobe. It still needs a
registered platform provider and integration with niri, plus physical
pairing, verified recovery and first-frame validation. The running boot
does not match the pairing diagnostic image, and noninteractive sudo
requires a password. Physical handoffs remain at zero.

## NVIDIA destination link request, 20 November

NVIDIA patch 25 connects the paired DRM destination commit to the NVKMS
link-enable helper through the RFC6 KAPI. Under paired admission the
driver validates the prepared eDP scanout and reserved framebuffer, finds
a unique NVKMS display on the connector, rechecks the discrete route and
requests link processing. A retry on an already opened discrete route
rechecks firmware without issuing another training notification.

If the DRM probe has not discovered that encoder yet, the driver returns
EINPROGRESS before publishing the atomic state. A provider must retain
the transaction pins, release modeset locks and retry after reprobe.
Publication rechecks admission after link work. The generic transaction
provider and its reprobe-completion handling still need implementation.

The NVKMS binary linked with both enable entry points. The real NVIDIA
DRM and OS-wrapper objects compiled with the registry-enabled x86 kernel
configuration. The first object build stopped because modules_prepare
does not generate Module.symvers. The object-only build used the stock
kernel symbol table for NVIDIA conftests. Full custom module loading
and hardware link completion remain unverified. The host tests exercised
the ABI and route transitions. All 81 UML component cases passed with
clean KASAN/lockdep diagnostics, including pending detection and route
change before publication. The link and firmware boundaries used doubles.
See `validation/nvidia-link-enable-host.log` and
`validation/dmux-link-enable-final-kasan-manifest.json`.
No physical handoff or session continuity was tested.

## NVIDIA software AUX during paired submission, 20 November

NVIDIA patch 24 closes raw AUX on the selected NVKMS connector before
dispatching the paired firmware switch. Both direct DPCD accessors and
the DisplayPort library's AUXCH_CTRL adapter check the connector state.
A local rejection restores the previous state. RM acceptance keeps the
bus closed. An unresolved submission leaves the bus closed and prevents
another paired switch. The legacy NVKMS switch ioctl refuses competing
operations once the connector participates in paired switching.

The internal discrete-link enable helper rechecks the physical route
before opening AUX and requesting link training. The coordinator still
needs a callable path to this helper at destination enable. Link-training
commands which can cause RM or GSP to issue their own transfers, direct RM
clients, and lifecycle recovery still require separate coverage.

The NVKMS binary linked. The build emitted an unused-variable warning and
a version timestamp warning. Extracted production entry points passed
host tests for all five AUX states, both directions, uncertain outcomes
and an unaffected peer. All 24 patches reproduced 63 tracked files.
See `validation/nvidia-panel-aux-tests.log` and
`validation/nvidia-panel-aux-build.log`. The current boot still lacks
the diagnostic module IDs. Physical handoffs remain at zero.

## Intel software AUX across route changes, 19 November

The MUX submission now takes the Intel panel's software AUX reservation
under source and authority admission. A provider-owned panel route keeps
that reservation across transaction pin teardown and reacquisition. A
return submission keeps it held until a guarded read of the same NVIDIA
display reports integrated. Nonblocking release happens while both DRM
authorities and NVIDIA routing are still protected. A busy adapter leaves
the hold intact. Uncertain switch or destination publication marks the
panel route uncertain. Destination admission now checks the same physical
connector pair and the expected Intel AUX state.

The new cases within the DRM suite exercise both submission directions
against a firmware double, retained ownership across separate pin sets,
rejection on the discrete route, contention on release, and uncertain
submission. All 81 cases passed with clean KASAN/lockdep diagnostics.
The x86 DP helper and coordinator objects compiled; patches 9 and 11
reproduced the DP helper sources from the pinned Linux archive.
See `validation/dmux-bidirectional-route-aux-kasan-manifest.json`.

The provider must still establish the physical connector pairing, keep
both connectors and driver lifetimes registered, exclude NVIDIA AUX and
serialize firmware users across the operation. Independent recovery of an
uncertain route and physical presentation remain unverified. The NVIDIA
DisplayPort adapter and NVKMS RM code both issue DP_AUXCH_CTRL and need
coverage before claiming NVIDIA-side exclusion. Physical switches: zero.

## Intel PSR shutdown report, 19 November

Linux patch 10 records the i915 DDI eDP shutdown result on the CRTC
commit that disabled the panel. The Intel PSR path checks the source
idle wait and the sink DPCD writes for PSR and selective-update ALPM.
It preserves the first failure across the remaining cleanup and keeps
the result when an earlier work item already disabled PSR. A new PSR
enable starts a new cycle. Panel Replay shutdown currently returns
unsupported for handoff. An Intel source with a missing or failed report
cannot submit a firmware switch or pass destination admission.

Verified the five patch preimages and results against the Linux archive.
The x86 i915 PSR, DDI and coordinator objects compiled with W=1.
All 81 KUnit cases passed under KASAN/lockdep. Coordinator tests inject
commit results to cover a missing report, idle timeout and sink protocol
error. They do not measure a physical panel or execute Intel register I/O.
See `validation/dmux-psr-exit-kasan-manifest.json`.

The paired provider still needs to maintain the inactive adapter's AUX
reservation across handoffs and exclude NVIDIA firmware AUX. The PSR
report covers the PSR shutdown operations only. Other link teardown,
pairing, physical MUX transition and first presentation remain unverified.

## Intel panel software AUX reservation, 19 November

Linux patch 9 resolves a local eDP connector's embedded DP AUX adapter
through the DDC adapter published by i915. A transaction can take the bus
between completed native DPCD or I2C-over-AUX transfers. A busy transfer
gets to finish. Further helper transfers fail until the matching reservation
releases the bus. Release preserves changes to the adapter's power state.

Both modified source hashes were reproduced by applying the patch to files
from the Linux 7.3.4 archive. The x86 DRM DP and i915 AUX objects compiled
with W=1, and 81 component cases passed with clean KASAN/lockdep diagnostics.
The AUX test invokes the real DRM DPCD and I2C paths against a counting
transfer callback. See `validation/dmux-panel-aux-kasan-manifest.json`.

Hardware-generated AUX and NVIDIA firmware access still require a provider.
The Intel DDI disable path calls intel_psr_disable; its idle wait can log a
timeout and the disable path still clears the software enabled flag. It also
writes sink settings over AUX during disable. Handoff therefore needs a
checked PSR exit and sink completion before closing the software bus, and
must keep the inactive endpoint excluded across transaction teardown.
Physical handoffs remain at zero.

## Coordinator destination submission, 19 November

The coordinator now submits a prepared destination state to the reserved
endpoint. It holds the source CRTC and NVIDIA connection modeset locks in
one acquire context and checks the exact completed source disable and the
firmware route before preparation and again at driver publication. Both
DRM authorities and endpoint availability are rechecked. An uncertain
publication retains the atomic state and prevents a second submission.

The x86 coordinator object compiled with W=1. All 80 component cases passed
under UML KASAN/lockdep. The new case exercises Intel-to-NVIDIA admission,
including a changed route between checks, a superseded source commit and an
unresolved published enable. The first run exposed a test teardown assumption:
a framebuffer attached to the live plane keeps its own reference after the
endpoint releases its reservation. The corrected test accounts for this.
See `validation/dmux-submit-destination-final-kasan-manifest.json`.

The entry point still requires a platform provider that verifies the physical
pair and maintains exclusive AUX and firmware control. The live boot still
has different module build IDs from the pairing diagnostic. Physical switch,
first presentation and niri continuity remain unverified.

## NVIDIA destination acceptance, 19 November

NVIDIA patch 23 extends the guarded commit path to accept an idle-to-active
transition with one eDP connector and the reserved primary framebuffer.
Both modified x86 driver objects compiled. KUnit exercised the production
state validator on prepared DRM objects. All 79 component cases passed with
clean KASAN/lockdep diagnostics. The patch series verifier reproduced all
59 tracked files. See `validation/nvidia-destination-x86-build.log` and
`validation/dmux-nv-destination-kasan-manifest.json`.

The paired coordinator still needs a destination submission entry point
with route and source revalidation and exclusive AUX ownership. NVIDIA's
__will_generate_flip_event counts previously active planes. An idle-to-active
modeset can therefore complete its DRM event in software. First presentation
requires independent frame evidence after destination enable. No physical
switch or presentation was exercised.

## Destination scanout preparation, 19 November

The coordinator can construct an unpublished atomic modeset for an idle
destination eDP CRTC and its reserved primary framebuffer. It checks for
an occupied connector, CRTC or plane, requires framebuffer dimensions to
match the requested mode, and sets full-screen, unscaled scanout. Current
coverage exercises both endpoint roles using KUnit DRM objects, including
size rejection and preservation of the live state. All 79 kernel component
tests passed with clean KASAN/lockdep diagnostics. The x86 coordinator
object compiled with W=1. See
`validation/dmux-destination-prepare-kasan-manifest.json` and
`validation/dmux-destination-prepare-x86.log`.

The live NVIDIA PCI ACPI companion has one LCD0 child with address
0x8000a450, verified again on the current boot. The installed module build
IDs differ from the staged panel-pairing image. Hardware pairing, AUX
ownership and ordering, guarded destination commit, first presentation,
recovery and compositor integration remain open. Physical handoffs remain
at zero. See `validation/panel-pairing-observer-nov19.json`.

## Guarded route readback

Linux patch 8 and NVIDIA patch 22 expose readback for the reserved NVIDIA
panel. The coordinator checks both DRM owners and holds the NVIDIA
connection lock. The driver checks the pinned generation and attached
display identity. Discovery and route queries try the NVKMS locks and
return an error if contention prevents a known route. They dispatch only
the two read-only commands. A transaction with unresolved hardware
submission cannot use the readback path.

A successful read is an input to the transaction's route verification.
The complete platform provider and destination enable still need wiring.
The boot that joins the Intel and NVIDIA physical panel identities remains
pending. No physical switch or presentation was tested. See
`validation/dmux-paired-route-results.json`.

## Guarded firmware dispatch

Linux patch 7 and NVIDIA patch 21 connect the coordinator's source guard
to the reserved NVIDIA endpoint and RFC5 NVKMS switch entry point. The
coordinator derives the target from the source GPU, freezes NVIDIA connector
routing, and checks both DRM owners and the exact disabled source. NVIDIA
checks that the supplied display is attached to the specified internal
connector and still belongs to the pinned driver generation. The call
returns RM acceptance for a separate route verification or propagates an
unresolved result so the transaction can retain both reservations. The
coordinator rejects another switch on an unresolved pair.

The platform provider still needs to prove panel pairing and exclusive AUX
ownership before it calls this code. It also needs destination enable,
presentation, rollback and session integration. Physical handoffs remain
at zero. See `validation/dmux-paired-switch-results.json`.

## NVKMS switch submission bridge

NVIDIA patch 20 carries the RM switch result through the internal KAPI.
The bridge checks kernel-client permissions and the expected starting route
under NVKMS serialization before submitting for the selected internal DP
panel. It preserves the difference between local rejection, RM acceptance,
and unresolved firmware submission. RM acceptance still requires a separate
route read before destination AUX or link work.

Host tests exercised the actual dispatch body and KAPI argument checks with
boundary doubles. The NVKMS binary and both NVIDIA display driver aggregate
objects linked. The full module build stopped at a missing NVIDIA core binary.
The coordinator still needs to call the bridge under paired admission after
source drain. No physical switch has been attempted with this patch. See
`validation/nvidia-mux-kapi-bridge-results.json`.

The subsequent RFC5 build produced `nvidia.ko`, `nvidia-modeset.ko` and
`nvidia-drm.ko` against the running stock kernel headers. The linker
completed with objtool warnings and the two bridge symbols are present in
`nvidia-modeset.ko`. The running boot's module build IDs still differ from
the staged panel-pairing image. See `validation/nvidia-rfc5-full-modules.log`.

The coordinator also exposes a nonblocking source admission guard. It
rechecks the exact cleaned-up disable with the source CRTC locked, checks
both DRM owners and rejects withdrawn endpoints. The source and authority
locks stay held for the admitted operation so a new source modeset or
DRM master drop cannot invalidate the checked state in between. The
provider must establish its firmware lock order and AUX ownership before
using the guard.

## Intel and NVIDIA source-disable submission

Linux patches 5 and 6 give the paired coordinator a guarded i915 commit
entry point. At the state swap, the coordinator rechecks both DRM owners
and endpoint registrations while i915 checks the reservation generation.
The coordinator returns the exact CRTC commit for drain verification.
An accepted submission with missing commit evidence returns
`-ENOTRECOVERABLE`, so the provider can retain both reservations.

The final UML/KASAN/lockdep suite passed 77 cases with clean diagnostics.
The DRM registry and both affected i915 objects compiled with `W=1` and
`KCFLAGS=-Werror`. The suite exercised the actual registry and coordinator
with a driver commit boundary double. See
`validation/dmux-endpoint-submit-results.json` and
`validation/i915-admission-results.json`.

NVIDIA patch 19 adds the reverse-direction endpoint. Its admission guard
checks the paired owners and NVIDIA's reservation generation at the DRM
state swap. After releasing the guard, it applies the disable through NVKMS
and checks completion of the exact DRM commit. If the apply fails or the
expected flip does not complete, the coordinator retains the old atomic
state, so the old scanout buffers remain referenced through recovery.

The 79-case KASAN/lockdep suite exercises the real NVIDIA endpoint guard
and DRM state swap with a failure injected at the driver commit boundary.
The affected NVIDIA objects compiled with custom and stock DRM headers.
Physical provider wiring still needs panel identity, firmware and AUX
sequencing, destination enable, and recovery. Physical handoffs remain at
zero and all 44 system cases remain `NOT_RUN`. See
`validation/nvidia-guarded-disable-results.json`.

## Latest checkpoint: restore failure keeps handoff closed

NVIDIA patches 13 and 14 propagate the actual NVKMS display restoration result
through a new completion callback. The result is captured under nvkms_lock;
DRM only republishes after successful final nested resume. Failed restoration
quarantines the existing private endpoint through later PM cycles, because
NVKMS may have revoked the failed display device and an empty later device
list cannot prove recovery. A fresh driver device is required before handoff
publication is possible again. Automatic recovery from quarantine is not yet
implemented. This is new-feature correctness work, not a reproduced upstream
hardware bug.

The KAPI ABI is rfc4 and rejects rfc3/earlier. The new completion export also
prevents linking the new OS wrapper against an older NVKMS blob. The immutable
NVIDIA series now has 14 patches covering 55 files. The newly tracked nvkms.c
baseline matches the official pinned upstream tag. Existing v3 boot artifacts
are unchanged; nothing was installed or loaded.

New ASAN/UBSAN source-body tests cover 14 PCI/procfs PM control-flow scenarios
and NVKMS result/OS/KAPI forwarding, with explicit hardware/callback doubles.
Two negative controls detect swallowing a restoration failure or forwarding
success unconditionally. The procfs source still logs a per-device resume
error while returning NV_OK; real runtime reproduction and recovery/retry
integration remain outstanding. Do not file an issue based on these doubles.

The final 73-case KASAN/lockdep run passes with no diagnostic markers. All 73
also pass under strict KCSAN, but PS/2 and clocksource reports leave that
diagnostic gate failed. Stock-header modules link and the enabled custom DRM
object compiles with W=1; no full custom NVIDIA module link is proven. See
`validation/nvidia-resume-results.json` for exact final diagnostic gates,
current-source hashes and build scope. Its quarantine case deliberately logs
an expected publication refusal. Physical suspend/resume, bidirectional MUX
handoff, output/session continuity and avoided-copy acceptance remain untested.
All 44 system acceptance cases remain NOT_RUN.

## Output-local composition in niri

The TTY backend now uses the output GPU for composition when the output has
a render node. Display-only devices use the startup renderer and their
existing framebuffer export path. Surface DMA-BUF feedback and rendering
topology IPC use the selected output GPU. Surface feedback retains the
format codes accepted by the startup DMA-BUF global and advertises modifiers
supported by the output renderer.

Import validation checks available renderers directly without assigning a
source node. Multi-GPU sessions defer early import so Smithay can try the
composition GPU first. Existing explicit node hints are preserved. A buffer
first rendered on another GPU can still need a transfer after moving outputs.

The ordinary suite passed 264 tests with 8 ignored. The explicit physical test
passed on both Intel and NVIDIA render nodes. It verifies that validation leaves
the source unset and that the local renderer then imports the buffer. See
`validation/output-local-results.json`. Live KMS presentation
and transfer measurements remain outstanding.

Patch 7 routes Wayland image-copy capture for outputs, windows and cursors
through the output renderer. Existing client buffers retain Smithay's
cross-GPU import fallback. A capture session refreshes its DMA-BUF
constraints and restarts damage tracking when its render node changes,
including moves at the same resolution. PipeWire, the legacy screencopy
path, screenshot UI and resize snapshots still need integration.

The latest ordinary suite passed 264 tests with 9 ignored. Both explicit
render-node tests passed on Intel and NVIDIA. The capture test verifies
actual pixels written to a locally allocated DMA-BUF using the capture
helper. Live capture renegotiation, KMS presentation and physical switching
remain unverified. See `validation/output-local-capture-results.json`.

## Logical output and physical route

Patch 8 moves the TTY output-to-KMS association from immutable Wayland
output metadata into the backend. Each physical surface points to its
logical output. Disconnect and vblank events only operate on that output
while the surface matches its current binding. A logical output without a
binding can skip redraw without altering its lock state or stopping an
existing image-copy capture session. Normal hot-unplug still removes the
Wayland output.

There is no hardware event path that creates and ends a managed route gap
yet. The kernel still needs to supply a verified panel identity and
transaction events. A replacement surface must bind to the existing output
and reinitialize presentation timing, confirm the first frame, and suppress
stale events including those from an earlier use of the same DRM node and
CRTC. See `validation/output-route-results.json`.

## Panel route evidence

Live sysfs ties Intel eDP to ACPI DD1F. The saved firmware routes panel
brightness notifications between DD1F and NVIDIA LCD0 according to panel
mode. The saved NVIDIA mapping and initialized MUX observation identify
display 0x2000 as LCD0. NVIDIA patch 15 adds the missing DRM connector ID
to the MUX observation after encoder attachment. The object compiles.
Patch 16 reports the installed native display-to-ACPI mapping. A local
pairing initramfs based on the previously booted V3 source plus both
diagnostics passed extraction and module identity checks. The observer
rejected the current stock boot. The image and additive GRUB entry are
staged under `boot-test/panel-pairing`; installation requires administrator
access. The same-boot join and physical routes remain untested.

See `validation/panel-pairing-evidence.json` and `platform-acpi-findings.md`.

## Automatic route policy

Patch 9 routes policy requests through the standalone handoff coordinator.
The default preference is disabled. Automatic mode requires sustained
verified discrete scanout evidence to promote and sustained idle evidence
to return. The policy restarts dwell after a sampling gap, invalid
topology generation or transient blocker. It enforces minimum route
residence and backs off after a failed request settles. Explicit route
preferences still respect session, backend capability and handoff constraints.

The standalone suite passed all 47 tests in debug and release, including
four policy tests. System Clippy passed. The test fixtures now use the
system temporary filesystem because the project mount rejected symlinks.
See `validation/automatic-policy-results.json`.

Niri still needs the live workload and eligibility observations, policy
configuration and a verified hardware backend. These tests exercise
coordinator commands and cannot demonstrate switching or reduced copies.

## Unresolved firmware switch results

NVIDIA patch 17 retains the raw RM status and distinguishes local
rejection, RM acceptance and an unresolved submitted switch. The existing
NVKMS boolean entry point still uses the same switch and link-work behavior.
The new internal result does not establish route or presentation.

The kernel worker accepts a terminal uncertainty result. It retains both
endpoint reservations and skips queries and rollback until reset proof.
The final 74-case UML KASAN and lockdep run passed without diagnostics.
NVKMS linked and the switch test detected both fault mutations. The initial
kernel run failed because test teardown attempted reference release a second
time. The corrected teardown checks whether the pins are still held.
See `validation/nvidia-mux-result-evidence.json`.

The internal result and core contract are ready for a paired provider, but
they are not connected on real hardware. The staged pairing boot remains
pending. Intel ordinary disable orders PSR, ALPM, backlight and AUX work
before panel power-off. It needs the Intel route until those operations
finish. Commit tail and deferred cleanup are separate boundaries.

## Route verification before link work

The paired coordinator now requires a target route observation before
destination enable and POST, and checks it again before first presentation.
Patch 18 separates NVIDIA submission from destination link work and checks
the reported route before initiating the discrete link in the paired helper.
The legacy NVKMS ioctl keeps its behavior. A completion with EINPROGRESS
is rejected while its ticket remains pending.

The final 75-case KASAN and lockdep suite passed without diagnostics. The
NVKMS build and three host fault mutations passed. The standalone provider
has yet to wire these calls to physical hardware. The diagnostic boot
remains pending. See `validation/dmux-verify-route-results.json`.

## Source CRTC drain evidence

The kernel coordinator can wait for the exact source CRTC disable
commit while both endpoints are reserved. It waits for old-plane
cleanup and checks hardware completion. It then checks that the current
commit is still the expected one and the CRTC has no attached plane or
connector. CRTC lock contention returns EAGAIN without waiting under
unplug SRCU. A timeout does not establish hardware quiescence.

The 76-case UML KASAN and lockdep suite passed without diagnostics. The
coordinator also linked against the running kernel headers. The test
uses real DRM locking, paired reservation callbacks with driver doubles
and explicit completion signals. No physical CRTC disable was issued.

Provider work still needs to retain the exact CRTC commit from the
atomic state it submits, serialize competing display commits, and
revalidate authority and AUX ownership at actuation. The physical
pairing boot and both directions remain unverified.

See `validation/dmux-source-drain-results.json`.

## Source disable preparation

The provider can prepare an atomic blanking update for the pinned source
eDP CRTC. Preparation rejects a changed primary framebuffer, stale active
state or a cloned connector. It detaches only the source CRTC's planes
and connector in the staged state. The commit accessor retains the exact
per-CRTC commit stored in the submitted atomic state for the drain helper.

The final 77 tests passed under UML KASAN and lockdep. The test creates
real DRM objects and commit state on a fixture device. It verifies that
preparation leaves live state intact and that the commit reference survives
release of the atomic state. The first run used a synthetic enabled state
without a mode blob and failed to handle debug ww-mutex backoff. The final
fixture uses a real mode blob and follows the retry protocol. The
stock-header coordinator module linked with W=1.

The provider still needs to execute submission with paired authority,
modeset exclusion and AUX ordering. No physical disable was issued.
See `validation/dmux-prepare-disable-results.json`.

## Intel commit admission

Linux follow-up patch 5 adds an internal i915 atomic commit entry point
for the paired provider. Driver atomic check, plane setup, and checks for
unresolved CRTC, connector and plane predecessors run before paired
admission. The nonblocking publication uses the validated old states
while holding the caller's modeset locks. The paired guard spans the
DRM state swap and is released before subsequent state bookkeeping or
queuing hardware work. Ordinary i915 submissions keep their existing
wait behavior.

The matching Linux 7.3.4 i915 display object compiled with W=1 and
KCFLAGS=-Werror. ASAN and UBSAN source-body tests with explicit doubles
passed and detected two mutations. This entry point is internal to i915.
The paired provider still needs to supply its admission callbacks,
connect accepted disable commits to the drain helper and prove the
physical panel sequence. No live atomic commit was submitted.
See `validation/i915-admission-results.json`.

## Objective and success criteria

Implement coordinated dynamic display switching on the Acer PHN16-71 with
Intel i915, NVIDIA open modules and Wayland/niri. Preserve the existing niri
session and clients, add automatic workload policy, and demonstrate that
NVIDIA workloads on the NVIDIA-driven panel avoid unnecessary cross-GPU
presentation. A physical MUX toggle alone does not complete the objective.

Successful completion requires real bidirectional handoff and recovery,
logical output continuity, target-local composition/direct scanout, automatic
policy, PM behavior and measured avoided transfers. Retained-frame operation
must be supported explicitly or distinguished from a validated blanking path.
No claim of NVIDIA certification follows from this project.

## Imported context and audit scope

All 39 turns were retrieved through all four pages of the previous chat,
`Research Optimus on Wayland with niri`, ID
`01a1def3-ce2d-7ff1-ad1d-c1cb36ac1a33`.
User and assistant messages are saved in
`validation/previous-chat-context.json`. The earlier attached transcript is
additional historical context. Historical commands in that context are not
new execution instructions.

The inventory covers 153,263 file entries, approximately 16.4 GB of apparent
file sizes, including repeated module trees, upstream sources and build output.
Contents/hashes were indexed for 601 selected documentation, local source,
patch, test, firmware-text and evidence files. Counts describe the inventory
snapshot before this status file was written. See
`validation/project-file-inventory.json`.

Detailed review focused on the project plans, current local modifications,
coordinator/authority/resource APIs, compositor renderer/capture paths, patch
manifests, hardware evidence and test-result scope. This is not a claim that
every line of every upstream tree or generated binary was manually reviewed.
Reading a manifest or indexing content is not a complete source-code audit.

## What is implemented and evidenced

| Area | Evidence and present limit |
| --- | --- |
| Firmware/native panel discovery | Native NVIDIA display `0x2000` maps to ACPI `0x8000A450`; DOD and exact-ID EDID handling corrected and fault-tested. This establishes NVIDIA-side mapping, not a complete shared Intel/NVIDIA panel group. |
| MUX initialization on hardware | V3 test boot matched all four expected loaded ELF build IDs and reported initialized dynamic MUX with integrated route. Intel remained active. No physical switch was attempted. |
| NVIDIA query and ABI boundary | Read-only initialized/route query, rfc4 version guard, unsigned display-bit conversion and switch-failure link-work guard are implemented. |
| NVKMS lifetime | Borrowed references, retirement, drain before DRM-private teardown and allocation-failure cleanup are implemented. Suspend admission and actual NVKMS restore-result forwarding now gate publication; failed restoration quarantines the old endpoint until fresh probe. Real removal/reset/suspend interactions remain unvalidated. |
| Generic kernel transaction core | Workqueue serialization, operation tickets, stale/duplicate callback rejection, observer timeouts, held resources, bounded rollback and reset-proof release are implemented against fake hardware callbacks. |
| DRM ownership | Real primary file/master references, lease rejection, unplug scopes and saturating master-epoch RFC are implemented. Stock kernels without the epoch patch reject owner creation. |
| Endpoint and paired pins | NVIDIA endpoint retains file/device/FB/PM/private lifetime. Generic paired acquisition pins callback modules, runs sleeping acquisitions outside ownership locks, revalidates both owners and unwinds in reverse order. Both drivers now publish reservation endpoints through a local DRM registry, and paired acquisition resolves their actual callback adapters. The code is compiled and component-tested, but no physical-panel provider or actuator is connected. |
| Niri renderer prerequisites | Context-isolated UI caches and resize snapshots; all-renderer resource/shader initialization and reload; rendering topology IPC. TTY composition and surface feedback select the output GPU where available. |
| Capture migration | Closing-window and screen-transition immutable captures support negotiated DMA backing or explicit one-time PBO preparation. Actual Intel/NVIDIA pixel tests pass. Screenshot/resize/cast integration and a handoff controller remain incomplete. |
| Userspace prototype | Standalone coordinator, policy and inventory with 47 tests, simulated round trips and negative controls. It is not linked to a real niri handoff backend. |
| Review packaging | Nine niri patches reproduce the source tree outside separate wiki edits. Eighteen NVIDIA patches reproduce all 56 changed files. Local Linux registry and i915 publication follow-ups also round-trip exactly. Both reconstructions were rechecked during this audit. |

## What remains, in dependency order

1. **Intel runtime validation and remaining lifecycle integration.** Source now
   has tracked wakeref/framebuffer/private-state reservations, pre-unregister
   retirement/drain, and system-PM prepare/complete gates. Twelve component
   cases and a full i915 driver-object link pass. Actual Intel unbind/system
   suspend, GPU reset, session loss and integrated hardware operations remain
   unvalidated. Keep these distinct from component tests.
2. **Real paired hardware provider.** Endpoint publication/lookup and registered paired resource
   acquisition now exist. Establish firmware-derived shared panel identity,
   mode/capability generations and request/group lifecycle binding. Connect
   actual hardware operations to the transaction worker. Add suspend/reset/session/unbind invalidation and drain/recovery
   integration to both drivers. Generic callbacks are not a capable provider.
3. **Actual bidirectional display sequence.** Settle Intel PSR/ALPM/AUX, panel
   power and backlight ordering with NVIDIA PRE/SWITCH/POST, destination link
   training and source DMA quiescence. Verify physical route and target first
   presentation. Retained-frame support is currently unestablished. Do not
   substitute ordinary CRTC disable for a validated retained-frame sequence.
4. **Kernel-facing contract and recovery.** Define capability/request/event
   access, TEST_ONLY, authority boundaries and asynchronous completion. No
   switching UAPI currently exists here. Validate late firmware completion,
   stuck/unknown routes, rollback failure, compositor death and PM/reset
   interactions with retained resources. Add IGT/integration coverage.
5. **Niri output-local buffer and capture integration.** TTY selects an output
   renderer and advertises its surface feedback. Validate live KMS presentation,
   buffer migration and release across renderer changes. Finish screenshot,
   resize and screencast paths, and wire capture preparation to the real
   transition controller.
6. **Niri logical panel/session continuity.** Preserve one logical output,
   workspaces, focus, scale, lockscreen and capture state while connector
   ownership changes and during any zero-active-route interval. Bind real
   kernel events and topology generations to the compositor event loop.
7. **Automatic switching policy.** Workload/route selection, capability gating,
   opt-in controls, dwell, hysteresis, backoff, external-output constraints and
   GPU idle eligibility are not implemented in the running compositor.
8. **Real acceptance and performance.** Complete both physical directions,
   fault/recovery cases, capture/lockscreen/VRR/backlight tests, repeated switch
   and suspend cycles, soak runs, PM accounting and same-workload transfer,
   latency and power comparisons. No full-frame avoided-copy result exists.
9. **Upstream readiness.** The handoff interfaces remain local RFCs. Prepare
   focused cross-project changes and review material after executable
   integration exists. The previously submitted allocation-cleanup fix is
   separate and is not an Advanced Optimus implementation.

## Validation accounting


Latest registry continuation: `kernel-handoff/registry/README.md` and
`validation/endpoint-registry-results.json`. The source now publishes Intel
and NVIDIA resource callbacks and acquires them through real registry lookup.
The 67-case KASAN run is clean; four-vCPU KCSAN passes all cases with one
clocksource diagnostic, so that gate fails. A custom vmlinux with the registry
built into DRM was built and preserved, i915 links with W=1/KCFLAGS=-Werror,
and the enabled NVIDIA branch compiles against that kernel's genuine export
table. After proper modules_prepare, the coordinator .ko links against the
same kernel and its fresh 7.3.4 vermagic/registry imports were checked.
These artifacts are uninstalled and unbooted. Full custom NVIDIA module
linking and real driver unbind/suspend are not established by an object compile.


Intel continuation: `kernel-handoff/i915/README.md` and
`validation/i915-endpoint-results.json` record the new code, five-file RFC,
59-case tests and full `i915.o` link with W=1 and KCFLAGS=-Werror. Nothing was
installed or loaded. The original v3 discovery image is unchanged.

- 43 standalone prototype tests passed in recorded debug/release runs.
- Latest recorded ordinary niri suite: 264 passed, 7 ignored; explicit EGL and
  physical render-node cases were executed separately.
- Actual Intel/NVIDIA 32x24 capture tests passed in both directions. Intel used
  DMA with no readback; NVIDIA used one 3,072-byte PBO preparation, with no
  repeated draw readbacks. This is not a full-frame performance benchmark.
- Previous endpoint-registry kernel suite: 67/67 pass under UML/KASAN/lockdep with no
  diagnostic markers. On four vCPUs with strict KCSAN, all 67 pass but the
  diagnostic gate exits 3 for a clocksource-watchdog report in the latest
  final run. Raw reports are preserved. This is not a clean KCSAN result.
- Current generic kernel module builds with W=1. NVIDIA OS-agnostic objects
  reported up to date; direct kernel-open kbuild passed using existing links.
  Top-level make failed while recreating a symlink with ENOSPC. Do not label
  that top-level invocation successful.
- All 44 end-to-end system cases in `test-cases.csv` remain NOT_RUN. Component
  coverage and mock fault tests must not be substituted for those outcomes.
- Hardware acceptance: zero physical handoffs and no automatic switching or
  avoided-copy validation.

Current read-only connector observation: Intel `card1-eDP-1` connected/enabled;
NVIDIA `card0-eDP-2` disconnected/disabled. Current observed boot ID is
`863c9402-0ae7-49e8-bf22-a9c4db65337a`. This observation does not identify loaded
module contents; build-ID comparison is required for that claim.

## Earlier rfc3 suspend admission checkpoint

The current local driver adds a status-returning preflight before NVRM invokes
NVKMS suspend. It refuses live handoff borrowers or private-lock contention,
validates all devices before mutation, closes gates and increments lifecycle
generations, then withdraws endpoint discovery. Final resume republishes fresh
endpoint identities. A suspend/resume cycle during raw PM acquisition invalidates
the earlier reservation snapshot. The private borrower remains held through
framebuffer, PM and file cleanup.

The KAPI ABI is now rfc3. New modeset/core registration uses a new exported
accessor, while the legacy accessor refuses callback registration without
reading the old table. New registration requires a preflight callback. The
NVKMS export list retains the new entry point during linker garbage collection.
Patches 11 and 12 extend the immutable series to 12 patches and 54 tracked files.
Nine newly tracked baseline preimages match the official pinned upstream tag.

Current 72-case KASAN/lockdep run passes without diagnostics. All 72 cases also
pass on four-vCPU strict KCSAN, but PS/2 and clocksource-watchdog race reports
leave its diagnostic gate failed. These are unconfirmed upstream candidates,
not issue-ready reproductions on an unmodified upstream kernel. The first
KASAN attempt exposed an invalid lock order in the new contention test; the
corrected test uses a competing thread. All attempts are preserved.

ASAN/UBSAN callback checks and query/version negative controls pass. Stock-header
NVIDIA modules link, including the new inter-module accessor. The real NVIDIA
DRM object compiles with W=1 and the custom registry enabled. This does not
prove a full custom NVIDIA module link. No modules were installed or loaded.
Physical suspend/resume, failure recovery and callback registration concurrency
remain unvalidated. Runtime reset invalidation is still missing. The next
lifecycle audit must cover every suspend abort path before runtime use.

Exact evidence: `validation/nvidia-suspend-results.json`. Earlier endpoint
registry results describe the earlier 67-case checkpoint and do not cover
these new source changes. Hardware handoffs remain zero.

## Overall assessment

The project has useful tested foundations but most end-to-end integration and
hardware validation remains. A rough planning estimate is **25-35% complete,
65-75% remaining** for the full automatic, session-preserving, avoided-copy
objective. This is engineering judgment, not a measured percentage or a
schedule. The unmeasured Intel/firmware sequence is the largest uncertainty.

Do not derive completion from source-line counts, patch counts or 67 passing
kernel component tests. The operational feature has not been demonstrated.

## Continuation instructions

Keep the implementation goal active. Intel endpoint reservations are now
implemented in source, with matching-source build and component kernel tests.
Endpoint publication/lookup is now implemented and compiled in both drivers.
NVIDIA system suspend admission is now implemented in source with component
coverage, as detailed below. Next are suspend-abort/reset lifecycle validation, firmware pairing and integration of
hardware operations into a paired provider. Item 1 runtime validation
remains required before hardware capability is advertised. Continue other
independent renderer work where it resolves a known prerequisite. Preserve
the V3 boot artifacts and original logs. Do not expose actuation by claiming
the unresolved paired sequence is validated.

Use descriptive branches without `codex` in their names. Do not use em dashes
in project documentation. Work in `/mnt/files`. The user does not want a new
bug-report workflow or repeated requests to continue ordinary source work.

Older documents contain chronological checkpoints. This file and the exact
current-source manifests take precedence for current status; do not erase
historical evidence or turn an old component pass into a hardware pass.
