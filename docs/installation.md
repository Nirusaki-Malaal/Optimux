# Installation

Start the installer:

```sh
curl -fsSL https://raw.githubusercontent.com/Nirusaki-Malaal/Optimux/main/install.sh | sh
```

For the complete current source stack:

```sh
curl -fsSL https://raw.githubusercontent.com/Nirusaki-Malaal/Optimux/main/install.sh | sh -s -- --source --install all
```

The installer detects niri or Plasma/KWin and checks the reviewed hardware,
firmware, driver and kernel recipes before installation. From a TTY, add
`--compositor niri` or `--compositor kwin`. Use `--check` or `--plan` for a read-only
report. Source installation builds the selected compositor and external driver
modules, not the kernel. Missing dependencies use the available pacman, DNF or apt tooling.

| Component | Installation |
| --- | --- |
| NVIDIA and handoff modules | DKMS, matching headers, checked initramfs |
| niri or KWin | Private patched compositor and separate login entry |
| GUI and policy | Private versioned bundle, selected compositor adapter |

Source installation detects Linux x86-64 capabilities without a distro whitelist.
Package-manager and initramfs adapters are shared by all distributions.
External-module recipes currently cover Linux 7.3.6, NVIDIA
620.73.04/620.85.02, Acer PHN16-71 BIOS V1.20, and KWin 6.8.3/6.8.4.
Matching NVIDIA open DKMS sources are required; akmods-only providers need a
compatible build integration and are not replaced automatically. Non-Arch paths
have command/fixture coverage and still need end-to-end hardware validation.
Other driver or firmware combinations stop with a compatibility explanation. Sleep/wake is still
experimental. Installation alone does not establish physical switching support.

Arrow keys navigate, Space selects and I installs. C changes compositor and S
changes source/release mode. R rolls back only the control bundle. The default
prefix is `~/.local/lib/optimux`. Reboot after module installation, then choose
the Optimux session in the login manager. Switching stays disabled until loaded
module IDs match the installed stack. Auto is not enabled by installation.
The distribution compositor and running session are preserved.

The default source mode builds the current Git snapshot.
`--release` uses the checksummed catalog, currently niri only. `--source` builds
the downloaded commit or local checkout and never silently selects an older
release. See [installer details](../installer/README.md) for recovery and caching.

## Idle NVIDIA power

Intel owning the panel does not mean the NVIDIA GPU is suspended. On the tested
laptop, the driver reported RTD3 disabled with its default parameter. The explicit
setting in `components/packaging/integration/90-optimux-runtime-power.conf` selects
fine-grained runtime power management (`NVreg_DynamicPowerManagement=0x02`).
It takes effect when the driver is loaded again. Early-loaded drivers also need
that configuration in their initramfs. This setting permits idle suspend; active
NVIDIA workloads and display output keep the GPU available.

Inspect power without opening NVIDIA device nodes:

```sh
optimux power
```

The power screen shows whether the GPU is awake or sleeping, its PCI power
state, time in each state and whether the installed driver needs a reboot.
“Fine-grained idle PM: Selected” describes the loaded setting. “Sleeping” and
`D3cold` show actual runtime suspension at that moment.

On Linux 7.3, NVIDIA 620.73.04 also needs the filesystem-context backport in
`components/drivers/nvidia/runtime-power`. Without it, driver probe can report
`Not supported` even with `0x02` selected. Stock-kernel source preparation applies
the reviewed [upstream fix](https://github.com/NVIDIA/open-gpu-kernel-modules/pull/1512)
before external-module compilation. A reboot is needed to load the rebuilt
modules; no kernel-image or compositor build is required for this fix.

## Session dashboard

Run `optimux` in a terminal after installing the updated control component.
Arrow keys select actions, Enter opens them and Q exits. Power, log and update
views use Esc to return. The dashboard opens without submitting a GPU switch.
It uses the same compositor adapters, policy service and recovery helper as
the graphical application. It does not require root or additional Python packages.

`optimux status`, `optimux power`, `optimux logs`, `optimux updates` and
`optimux rules` open their terminal pages directly. Without a terminal they print
readable reports; add `--json` when a script needs machine-readable output. `optimux policy` exposes the existing policy
subcommands. A pending driver reboot is detected from staged and loaded module
build IDs, separately from whether an idle GPU is currently suspended.

Only `optimux` is installed as a public control command. Previous managed
`optimus-control` and `optimus-policy` links are retired during integration.
The system migration also moves its session helper outside PATH and removes
the old power-status wrapper. Use `optimux gui`, `optimux policy …` and
`optimux power` for those functions. The display manager uses the private
session helper; `optimux session` provides the explicit CLI entry point.
Environment variable names remain unchanged.

The power page shows readable state labels; D reveals driver identifiers.
The activity page shows one log at a time with real line breaks, wrapping and
error highlighting. Left/Right selects a file. Up/Down and Page Up/Down scroll;
Home/End goes to the beginning/end. R refreshes the current page. Tab or 1–5
switches between Overview, Power, Activity, Updates and Application rules.
