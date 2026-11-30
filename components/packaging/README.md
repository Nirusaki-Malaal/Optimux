# Component packages

The builder packages the GUI, policy, adapter, telemetry, optional shell helpers
and update queue independently. Installation selects a verified version and
preserves user configuration.

```sh
./install.sh doctor
./install.sh plan
./install.sh install --runtime /path/to/compatible/runtime
./install.sh verify
./install.sh rollback
```

These commands refer to the bootstrap inside a control bundle. The repository's
root `install.sh` starts the TUI installer.

A release is installed under `releases/<version>` and selected through `current`.
Rollback verifies and selects the previous release for future launches. Running
processes keep their existing binaries.

Userspace installation does not switch GPUs, enable Auto or restart the desktop.
The platform payload is experimental and profile-specific. A boot image must
pass the module-payload audit and a matching root-disk VM test before deployment.

The update hook queues work after a package transaction. Unknown versions remain
unavailable rather than blocking distribution updates. Build recipes still need
to be exported for additional upstream versions.
