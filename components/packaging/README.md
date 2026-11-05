# Optimus Control pre-release

This bundle separates the shared policy, GUI, compositor adapter, optional shell
integration and platform runtime. Only the Acer Predator PHN16-71 BIOS V1.20 with
the matched niri/NVIDIA/kernel stack is a hardware candidate. KWin and GNOME are
not implemented. NVIDIA hardware alone does not establish MUX support.

Inspect the installer plan before installing:

```sh
./install.sh doctor
./install.sh plan
sudo ./install.sh install
/opt/optimus-control/current/bin/optimus-control --status
/opt/optimus-control/current/bin/optimus-control
```

The default installs userspace against an existing `/opt/optimus-manual` runtime.
Use `--runtime /absolute/path` for another compatible runtime. Installation is
versioned, preserves user settings and does not enable Auto, restart the desktop
or switch the panel. New users start with Manual and execution disabled.

For the supported Arch/GRUB platform, the same installer can stage the full
matched runtime and add a separate boot/session option:

```sh
sudo ./install.sh install --prepare-platform
```

The stock boot entry and default remain unchanged. Reboot into the experimental
entry, then select the Optimus Control session. Boot files are backed up and
preparation failure restores the prior files and active release. This path has
staged-filesystem coverage; a clean-machine boot test is still required before
publishing it as a stable installer. Secure Boot signing is not prepared.

For an already installed platform payload, preview the plan with
`./install.sh prepare-boot`; `sudo ./install.sh prepare-boot --apply` writes it.

```sh
sudo ./install.sh verify
sudo ./install.sh rollback
```

Rollback selects the previous verified release for subsequent launches. It does
not unload a driver or replace a running compositor. The active session retains
its existing component set until login/boot as appropriate.

Component archives and their file inventories are checksummed. Publisher signing,
clean-machine boot validation and additional hardware/compositor validation are
not complete. This is a local alpha bundle, not a published universal release.
