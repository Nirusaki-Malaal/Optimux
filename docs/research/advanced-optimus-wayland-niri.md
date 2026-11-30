# Advanced Optimus on Wayland with nvidia-open and niri

Research date: 15 November 2026.

## Finding

NVIDIA's open kernel module source contains display MUX mechanisms, including initialization, pre-switch, switch, post-switch, and state-query operations. This is partial implementation support, not a complete, generally usable upstream Advanced Optimus feature on Wayland. NVIDIA's version-matched 620.70.06 README explicitly states that automatic fullscreen display MUX switching works on X11, but no Wayland compositor currently supports that functionality. [NVIDIA 620.70.06 Wayland known issues](https://download.nvidia.com/XFree86/Linux-x86_64/620.70.06/README/wayland-issues.html).

Advanced Optimus is a hardware and software system for dynamically routing a display between GPUs. It is not itself a public Wayland protocol. A laptop needs suitable MUX hardware and firmware; render offload settings cannot add them. [NVIDIA's technology description](https://www.nvidia.com/en-gb/geforce/news/rtx-laptops-advanced-optimus/).

## Firsthand observations on this machine

Read-only inspection found:

| Component | Observed state |
| --- | --- |
| Laptop | Acer Predator PHN16-71 |
| Kernel | 7.3.4-arch1-1 |
| Compositor | niri 26.04, reported build 8ed0da4 |
| Integrated GPU | Intel Alder Lake-S UHD Graphics, i915, PCI 0000:00:02.0 |
| Discrete GPU | NVIDIA AD107M RTX 4050 Laptop, PCI 0000:01:00.0 |
| Loaded NVIDIA driver | NVIDIA UNIX Open Kernel Module 620.70.06, confirmed through /proc/driver/nvidia/version |
| NVIDIA DRM | modeset=Y, fbdev=Y |
| Active panel | card1-eDP-1, connected and enabled on Intel |
| NVIDIA eDP connector | card0-eDP-2, disconnected and disabled |
| niri rendering | Startup journal identifies /dev/dri/renderD128, associated with Intel; NVIDIA initialized as renderD129 |
| Output mode | 1920 x 1200 at approximately 165 Hz, scale 1.25; VRR reported supported but disabled |
| Backlight | nvidia_wmi_ec_backlight |

The topology is a useful candidate for further MUX validation. Two eDP connectors do not prove that firmware exposes a usable runtime switch. No ACPI methods, MUX controls, connector overrides, module loads, or display configuration changes were performed. No performance benchmark or live handoff was attempted.

## What the NVIDIA source actually implements

Inspected release: 620.70.06, matching the loaded driver.

In `src/nvidia-modeset/src/nvkms-rm.c`:

- `MuxInit()` starts at line 5588. Internal-panel initialization supplies ACPI display mapping and panel EDID identity. The mapping at line 5612 contains a hard-coded ACPI/display pair, `0x8001a420` and `0x1000`, rather than general firmware discovery.
- `nvRmMuxInit()` starts at line 5684 and initializes display IDs reported as mux-capable.
- `nvRmMuxPre()`, `nvRmMuxSwitch()`, `nvRmMuxPost()`, and `nvRmMuxState()` start at lines 5707, 5750, 5805, and 5848.
- Operations require membership in the successfully initialized `muxDisplays` list. The switch path also contains AUX settling and NVIDIA link-retraining handling.

[Version-pinned NVIDIA display implementation](https://github.com/NVIDIA/open-gpu-kernel-modules/blob/620.70.06/src/nvidia-modeset/src/nvkms-rm.c#L5588).

`src/nvidia-modeset/interface/nvkms-api.h` declares `NVKMS_IOCTL_SWITCH_MUX`, `NVKMS_IOCTL_GET_MUX_STATE`, and PRE/SWITCH/POST stages. These are NVIDIA-specific NVKMS interfaces, not a generic DRM MUX contract available to niri through its ordinary KMS backend. [Version-pinned NVKMS interface](https://github.com/NVIDIA/open-gpu-kernel-modules/blob/620.70.06/src/nvidia-modeset/interface/nvkms-api.h).

The controls and structures are also visible in [ctrl0073dfp.h](https://github.com/NVIDIA/open-gpu-kernel-modules/blob/620.70.06/src/common/sdk/nvidia/inc/ctrl/ctrl0073/ctrl0073dfp.h). Open kernel source does not make the entire NVIDIA stack open: matching GSP firmware and NVIDIA userspace components remain required. [NVIDIA source README](https://github.com/NVIDIA/open-gpu-kernel-modules/blob/620.70.06/README.md).

A reported flags issue remains visible in this release: PRE and POST assign a flags field and then overwrite it with the direction. The default zero values make this numerically harmless today; merely replacing assignment with OR does not enable Advanced Optimus. Supporting a skip-PSR mode would require an explicit policy and correct field selection. The hardware-specific result reported in issue 1311 is evidence of a partial path, not proof that every platform can switch. [Upstream report](https://github.com/NVIDIA/open-gpu-kernel-modules/issues/1311).

## What niri currently does

I inspected both upstream v26.04 and upstream main commit `541d1389cda14ca9d97c76b16ce2dd5e241b0ce8`. The installed build reports a different short hash, so upstream v26.04 is a version baseline, not proof of identical downstream source.

In upstream v26.04 `src/backend/tty.rs`, the primary render GPU is selected at initialization around line 466. `render()` around line 1843 requests a renderer using `self.primary_render_node` and the output device's node. Choosing `debug.render-drm-device` affects that primary rendering choice; it does not route the physical panel. [niri v26.04 backend](https://github.com/niri-wm/niri/blob/v26.04/src/backend/tty.rs#L466).

There is an additional direct-scanout constraint in `surface_dmabuf_feedback()` around line 2780: advertised scanout formats are intersected with primary-renderer formats, and scanout tranches are restricted to linear modifiers when the output render node differs from the primary renderer. This can limit efficient NVIDIA-local client allocation while Intel remains primary. It is a concrete review target, not a reason to delete the workaround unconditionally. [niri feedback implementation](https://github.com/niri-wm/niri/blob/v26.04/src/backend/tty.rs#L2780).

The same broad rendering and feedback design remains visible in the inspected main revision. Niri already has multi-GPU and direct-scanout infrastructure, but neither inspected revision provides an Advanced Optimus handoff controller. Its FAQ describes the existing static MUX and render-device options. [niri FAQ](https://niri-wm.github.io/niri/FAQ.html#how-to-fix-lag-on-external-monitors-connected-to-a-hybrid-gpu-laptop).

## Which overhead can be removed

| Rendering and display arrangement | Consequence |
| --- | --- |
| NVIDIA client, Intel composition and Intel panel | Cross-GPU client-buffer access or transfer remains |
| NVIDIA client and composition, Intel panel | Cross-GPU display presentation remains |
| Intel composition, NVIDIA panel after a MUX switch | Desktop composition can still require cross-GPU presentation |
| NVIDIA client, NVIDIA panel, successful direct scanout | Client buffer can be scanned out locally without Intel composition |
| NVIDIA client and composition, NVIDIA panel | NVIDIA-local composed output is possible, including when notifications prevent direct scanout |

DMA-BUF sharing and explicit synchronization solve buffer exchange and ordering. They do not physically reroute the panel or guarantee that buffers stay in local VRAM. Avoid promising a fixed FPS gain or zero total overhead. At this machine's mode, one full 32-bit image per refresh corresponds to roughly 1.52 GB/s of pixel payload; this arithmetic is not a measured PCIe rate and excludes damage tracking, compression, modifiers, and other transfers.

## A credible upstream implementation

The following is a proposed development sequence, not an existing public API or an agreed patch series.

1. **Agree on generic display-MUX semantics with DRM maintainers.** Expose relationships between connectors sharing one physical panel, route ownership, capability discovery, transition completion, and failure recovery. Do not invent a niri-only NVIDIA protocol. NVIDIA's 2022 RFC proposed connector properties and paired modesets. XDC 2024 discussion also considered arming through sysfs. The interface design must be revisited with maintainers rather than treating either historical proposal as settled ABI.
2. **Implement coordinated driver handoff.** NVIDIA must connect its MUX machinery to the agreed interface and replace incomplete platform discovery. Intel i915/xe or AMD must cooperate on release/acquire, AUX access, link training, and PSR where supported. A black interval can be acceptable for an initial implementation if explicitly supported; a seamless transition requires coordinated panel retention.
3. **Represent cross-device sequencing honestly.** A normal atomic DRM commit operates on one DRM device. Do not claim that one existing atomic request can simultaneously transact Intel and NVIDIA devices. Define an ordered handoff with acknowledgments, timeouts, rollback, and recovery from compositor exit or device loss.
4. **Add the userspace abstraction below niri.** Expose the accepted KMS properties/events through the Rust DRM and Smithay layers where appropriate. Keep vendor-specific RM calls and firmware control out of niri.
5. **Add a niri handoff state machine.** Preserve the logical panel's workspace, focus, scale, mode, output rules, lock state, and clients while physical connector ownership changes. An eDP name change must not be treated as a wholly unrelated desktop monitor. Preserve the session through the zero-active-output interval and pause policy during suspend or a VT switch.
6. **Fix rendering locality independently.** First validate direct scanout of a dGPU client's buffer on the dGPU output. Then support output-local composition or a complete runtime renderer migration, including cached GPU resources, imported buffers, capture, and DMA-BUF feedback. Merely changing `primary_render_node` is insufficient. Review the linear-modifier workaround with fallback rendering guarantees and regression coverage.
7. **Start with explicit switching, then add policy.** First establish reliable bidirectional handoff. Automatic fullscreen policy should use actual buffer/device and scanout eligibility, with hysteresis and rollback. App names or PRIME environment variables alone do not establish buffer residency. Existing client processes are not transparently migrated to a new rendering GPU by switching the MUX.
8. **Validate the promised benefit.** Record successful KMS presentation, renderer/output GPU identity, direct-scanout decisions, transfer activity, frame times, and idle power. Exercise overlays, capture, VRR, mixed monitors, lid events, suspend, VT changes, repeated switching, failures, and client survival. Compare against both hybrid and static dGPU-only baselines.

Primary design references: [NVIDIA XDC 2024 presentation](https://indico.freedesktop.org/event/6/contributions/297/attachments/193/267/Mux_presentation_XDC_2024.pdf), [2022 RFC original URL](https://lists.freedesktop.org/archives/dri-devel/2022-November/379107.html), and [firsthand Display/KMS meeting report](https://melissawen.github.io/blog/2024/11/19/summary-display-kms-meeting-xdc2024). The RFC archive rejected direct retrieval during this session; its link is independently present in NVIDIA's slides. The meeting report confirms that API design and cross-driver coordination were still being discussed in 2024.

## Existing experimental evidence

`ProgrmerJack/predator-mux`, inspected at `96b82bd9596d36c2871a5fa82bbef5e10f1464d7`, reports live Acer Predator panel switching under KWin. It uses an out-of-tree kernel module and synthetic connector events. The author reports about a one-second blank and preserved compositor process. These results were not reproduced here. [Project and implementation](https://github.com/ProgrmerJack/predator-mux).

It is not the requested upstream solution. Its copied ABI targets 610.57.04, whereas this machine runs 620.70.06; the project deliberately checks this. Its shell orchestration and recovery assume KWin. This machine's EC backlight also differs from the common per-GPU backlight arrangement described there. Do not equate the project's preflight with an ordinary passive inventory: its full checks can load a kernel module. No project scripts were executed.

## Recommendation

Pursue this as a DRM/NVIDIA/Intel plus Smithay/niri effort. A niri-only PR cannot supply the missing upstream kernel contract. The most useful independently developable niri contribution is rendering and scanout locality, alongside a hardware validation report for this PHN16-71. The decisive answer remains: NVIDIA-open has relevant MUX code, but complete upstream Advanced Optimus on Wayland and niri is not currently available in the inspected stack.
