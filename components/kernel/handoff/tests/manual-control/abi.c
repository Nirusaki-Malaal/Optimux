/* SPDX-License-Identifier: GPL-2.0-only */
#include <stddef.h>
#ifndef ABI_ONLY
#include <stdio.h>
#endif
#include "../../core/dmux_manual_uapi.h"

_Static_assert(sizeof(struct drm_mode_modeinfo) == 68, "mode layout");
_Static_assert(sizeof(struct dmux_manual_scanout) == 76, "scanout layout");
_Static_assert(sizeof(struct dmux_manual_request) == 208, "request layout");
_Static_assert(offsetof(struct dmux_manual_request, generation) == 16, "generation offset");
_Static_assert(offsetof(struct dmux_manual_request, scanout) == 24, "scanout offset");
_Static_assert(sizeof(struct dmux_manual_status) == 96, "status layout");
_Static_assert(offsetof(struct dmux_manual_status, transaction) == 16, "transaction offset");
_Static_assert(_IOC_SIZE(DMUX_MANUAL_SUBMIT) == 208, "submit ioctl size");
_Static_assert(_IOC_SIZE(DMUX_MANUAL_STATUS) == 96, "status ioctl size");
_Static_assert(_IOC_DIR(DMUX_MANUAL_SUBMIT) == _IOC_WRITE, "submit ioctl direction");
_Static_assert(_IOC_DIR(DMUX_MANUAL_STATUS) == (_IOC_READ | _IOC_WRITE), "status ioctl direction");

_Static_assert(sizeof(struct dmux_manual_bind) == 224, "bind layout");
_Static_assert(offsetof(struct dmux_manual_bind, scanout) == 40, "bind scanout offset");
_Static_assert(sizeof(struct dmux_manual_observation) == 64, "observation layout");
_Static_assert(sizeof(struct dmux_manual_unbind) == 16, "unbind layout");
_Static_assert(_IOC_SIZE(DMUX_MANUAL_BIND) == 224, "bind ioctl size");
_Static_assert(_IOC_SIZE(DMUX_MANUAL_ACK) == 64, "ack ioctl size");
_Static_assert(_IOC_SIZE(DMUX_MANUAL_OBSERVE) == 64, "observe ioctl size");

#ifndef ABI_ONLY
int main(void)
{
	printf("manual ABI %u, submit size %zu, status size %zu\n",
	       DMUX_MANUAL_ABI, sizeof(struct dmux_manual_request), sizeof(struct dmux_manual_status));
	return 0;
}

#endif
