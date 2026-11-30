# First physical manual-switch test

Installed test kernel: `7.3.4-optimus-manual`.
The revised publication/recovery candidate is ready for the next experimental
hardware test. The first attempt produced a black/corrupted panel. No physical
handoff has been verified yet. The active implementation goal is still incomplete.

1. Save your work and restart. Choose **Arch Linux - Optimus manual test
   (7.3.4-optimus-manual)** in GRUB.
2. At the login screen select **Niri (Optimus manual test)**.
3. In that session's terminal, run:

   ```sh
   /opt/optimus-manual/bin/switch-test nvidia
   ```

   When the retained desktop image is visible, answer `yes` within 20 seconds.
   The compositor then resumes live rendering. Move the pointer and type in
   your existing windows before confirming that input works.
4. Test the return route in the same session:

   ```sh
   /opt/optimus-manual/bin/switch-test intel
   ```

The helper prints its instructions before the desktop image is frozen.
If the requested image is black, wait for the 20-second observation period
and source recovery attempt. Type yes only when the requested or restored
desktop is actually visible.

The helper verifies the exact running compositor binary, loaded module IDs, same process and
boot, final route, retained window IDs, and your physical-frame/input
observations. It stores the result under `~/.local/state/optimus-manual/`.
Missing confirmation now requests guarded recovery after fresh kernel checks.
A restored source is recorded separately from a successful requested switch.
Recovery is still unverified on hardware. A HELD result
retains kernel resources and is not evidence of a successful switch.

The initial experimental path requires the normal-orientation internal panel
as the only active output, with no DRM leases. GPU connector scanning is
deferred while this manual binding lives. After returning to settled Intel
scanout, the binding can be released with:

```sh
/opt/optimus-manual/bin/niri msg panel-switch-unbind
```

To inspect progress:

```sh
/opt/optimus-manual/bin/niri msg panel-switch-status
```

The normal boot entry and normal niri session remain available. If the test
entry fails to start, select the normal Arch Linux entry on the next boot.
The test runtime has matching NVIDIA 620.70.06 libraries in its own directory.
System graphics libraries were not replaced. The complete versioned kernel
module tree is installed, including the filesystem modules needed after the
initramfs hands over to the root filesystem.

Verification evidence: `../../validation/manual-installed-readiness.json`.
Hardware failure recovery and both physical directions still need testing.
