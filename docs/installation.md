# Installation

The terminal installer downloads prebuilt userspace components. It does not
compile a kernel, switch GPUs or restart the session.

## Start the TUI

For a public checkout:

```sh
curl -fsSL https://raw.githubusercontent.com/Nirusaki-Malaal/Optimux/main/install.sh | sh
```

The repository is currently private. With GitHub CLI authentication:

```sh
gh api -H 'Accept: application/vnd.github.raw+json' \
  repos/Nirusaki-Malaal/Optimux/contents/install.sh | sh
```

For curl with an existing token in `GH_TOKEN`:

```sh
curl -fsSL -H "Authorization: Bearer $GH_TOKEN" \
  -H 'Accept: application/vnd.github.raw+json' \
  https://api.github.com/repos/Nirusaki-Malaal/Optimux/contents/install.sh | sh
```

Use arrow keys to navigate, Space to select and I to install. The confirmation
screen shows the selected components. R selects a verified previous control
release when one is available.

## Available components

| Component | Requirement |
| --- | --- |
| GUI + policy | Arch x86-64 and an existing compatible runtime |
| Prebuilt niri | Arch x86-64 and matching system libraries |
| Kernel modules | Existing runtime is retained; generic deployment is pending |

The default prefix is `~/.local/lib/optimux`. Downloads are checksummed against
the release catalog. Niri installation preserves the distribution binary and
running session. Installing the GUI does not enable Auto. Launch Optimux from the desktop menu
or with `~/.local/lib/optimux/control/current/bin/optimus-control`.

The niri component is staged for a future session. Installing it alone does not
configure a new Optimux display session or provide matching kernel modules.

```sh
python3 installer/cli.py --check
python3 installer/cli.py --plan
python3 installer/cli.py --prefix /custom/path
```

The supported hardware profile remains Acer PHN16-71 BIOS V1.20. Other machines
need validated platform and module packages before live panel switching.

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
