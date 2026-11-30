# Optimux

<p align="center"><img src="assets/optimux-3d.png" width="160" alt="Optimux"></p>

GPU panel switching for Linux. Optimux separates the policy, compositor adapter,
driver modules and control UI so each component can be maintained independently.

The tested profile is Arch Linux x86-64 on an Acer Predator PHN16-71, BIOS V1.20,
with Intel graphics and an RTX 4050. Manual switching runs on the stock Arch
kernel using external modules and a prebuilt niri component.

## Install

```sh
curl -fsSL https://raw.githubusercontent.com/Nirusaki-Malaal/Optimux/main/install.sh | sh
```

The repository is currently private. Authenticated installation and supported
components are covered in [the installer guide](docs/installation.md).

```sh
optimus-control
```

## Components

| Component | Role |
| --- | --- |
| Policy | Workload detection, app rules and switching decisions |
| niri adapter | Session discovery and renderer handoff |
| Kernel and driver modules | Panel routing, reservations and recovery |
| GPUI application | Manual controls and policy settings |
| Noctalia integration | Optional shell renderer updates |

KWin and GNOME adapters are planned. The installer does not enable Auto or
replace a running compositor. Kernel-module deployment requires a matching,
validated hardware profile.

- [Installation](docs/installation.md)
- [Source layout](docs/source-layout.md)
- [Component contracts](docs/architecture.md)
- [niri builds](docs/niri-component.md)
- [Performance results](docs/performance.md)
