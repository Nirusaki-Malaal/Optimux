/* SPDX-License-Identifier: GPL-2.0 WITH Linux-syscall-note */
#ifndef DMUX_MANUAL_UAPI_H
#define DMUX_MANUAL_UAPI_H

#include <linux/ioctl.h>
#include <linux/types.h>
#include <drm/drm_mode.h>

#define DMUX_MANUAL_ABI 1
#define DMUX_MANUAL_INTEL 1
#define DMUX_MANUAL_NVIDIA 2

struct dmux_manual_scanout {
	__u32 crtc_id;
	__u32 framebuffer_id;
	struct drm_mode_modeinfo mode;
};

/* The two fds must duplicate the original master files registered by the
 * platform integration. Intel is index zero, NVIDIA is index one.
 */
struct dmux_manual_request {
	__u32 abi;
	__s32 drm_fd[2];
	__u32 target;
	__u64 generation;
	struct dmux_manual_scanout scanout[2];
	__u64 reserved[4];
};

struct dmux_manual_status {
	__u32 abi;
	__s32 drm_fd[2];
	__u32 reserved;
	__u64 transaction;
	__u64 operation;
	__u64 generation;
	__u32 stage;
	__u32 state;
	__u32 route;
	__s32 error;
	__u32 done;
	__u32 pins_held;
	__u64 padding[4];
};

#define DMUX_MANUAL_CAP_SOFTWARE_ADOPTION (1ULL << 0)
struct dmux_manual_capabilities {
    __u32 abi;
    __u32 reserved;
    __u64 features;
    __u64 padding[2];
};

#define DMUX_MANUAL_ADOPTED (1U << 0)
#define DMUX_MANUAL_VISIBLE (1U << 1)
/* Explicit failure observation; never combine with ADOPTED or VISIBLE. */
#define DMUX_MANUAL_NOT_VISIBLE (1U << 2)

/* BIND validates the captured board, live connectors and full DRM masters.
 * It does not change the physical route.
 */
struct dmux_manual_bind {
	__u32 abi;
	__s32 drm_fd[2];
	__u32 display;
	__u64 generation;
	__u32 connector_id[2];
	__u64 padding;
	struct dmux_manual_scanout scanout[2];
	__u64 reserved[4];
};

/* OBSERVE reports a pending PRESENT or restored-source ABORT. ACK must
 * repeat the exact ticket, stage and route. VISIBLE is an explicit manual
 * observation of the physical panel, never inferred from a successful ioctl.
 * ADOPTED alone acknowledges software adoption, without a physical visibility
 * claim, on kernels advertising DMUX_MANUAL_CAP_SOFTWARE_ADOPTION.
 * ADOPTED means the compositor retains the selected FB and has adopted the
 * corresponding KMS binding. Freeze ordinary KMS commits until STATUS settles
 * the transaction. Neither flag grants DRM master authority.
 */
struct dmux_manual_observation {
	__u32 abi;
	__s32 drm_fd[2];
	__u32 flags;
	__u64 transaction;
	__u64 operation;
	__u64 generation;
	__u32 stage;
	__u32 route;
	__u64 reserved[2];
};
struct dmux_manual_unbind {
	__u32 abi;
	__s32 drm_fd[2];
	__u32 reserved;
};

#define DMUX_MANUAL_BIND _IOW('H', 0x42, struct dmux_manual_bind)
#define DMUX_MANUAL_OBSERVE _IOWR('H', 0x43, struct dmux_manual_observation)
#define DMUX_MANUAL_ACK _IOW('H', 0x44, struct dmux_manual_observation)
#define DMUX_MANUAL_UNBIND _IOW('H', 0x45, struct dmux_manual_unbind)
#define DMUX_MANUAL_CAPABILITIES _IOWR('H', 0x47, struct dmux_manual_capabilities)
#define DMUX_MANUAL_REAUTHORIZE _IOW('H', 0x46, struct dmux_manual_request)

#define DMUX_MANUAL_SUBMIT _IOW('H', 0x40, struct dmux_manual_request)
#define DMUX_MANUAL_STATUS _IOWR('H', 0x41, struct dmux_manual_status)

#endif
