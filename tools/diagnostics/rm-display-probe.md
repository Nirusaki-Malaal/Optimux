# Release-pinned read-only RM diagnostic

`rm-display-probe.c` uses official NVIDIA 620.70.06 headers. It refuses a different loaded driver release. `--self-test` checks the command whitelist without opening NVIDIA devices. `--read-only` allocates a private RM client/device/display-common query object, registers its GPU fd, requests four read-only controls, then frees its client and closes its fds. Exactly one NVIDIA GPU at instance/subdevice zero is required; the program refuses other topologies rather than guessing.

The controls are GPU_GET_ATTACHED_IDS, GPU_GET_ID_INFO_V2, SYSTEM_GET_ACPI_ID_MAP and SYSTEM_QUERY_DISPLAY_IDS_WITH_MUX. The whitelist rejects ACPI method execution, mapping setters and PRE/SWITCH/POST commands. The tool does not load modules, acquire NVKMS display ownership, change firmware, modeset or actuate a MUX. Resource allocation is scoped to its query client, not the running compositor's handles.

Both display queries returned NV_ERR_INSUFFICIENT_PERMISSIONS (0x1b) in the unprivileged run. Missing observations remain unknown and produce a nonzero exit; they are not interpreted as unsupported capability. Root execution is a separate user action. The private RM ABI is used only for this diagnostic, not proposed as a stable compositor interface.

This is not a kernel/firmware safety proof. It is intended to observe the actual loaded driver's mapping and eligible-display set before designing a mapping change.
