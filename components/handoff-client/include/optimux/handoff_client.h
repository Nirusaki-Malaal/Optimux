/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef OPTIMUX_HANDOFF_CLIENT_H
#define OPTIMUX_HANDOFF_CLIENT_H

#include <dmux_manual_uapi.h>

#ifdef __cplusplus
extern "C" {
#endif

/* DRM descriptors remain owned by the compositor. The client owns only fd. */
struct optimux_handoff_client {
    int fd;
    int drm_fd[2];
    __u64 generation;
};

/* Returns zero or negative errno. No call silently retries a submission. */
int optimux_handoff_open(struct optimux_handoff_client *, const char *path,
                         const int drm_fd[2], __u64 generation);
void optimux_handoff_close(struct optimux_handoff_client *);
int optimux_handoff_bind(struct optimux_handoff_client *, __u32 display,
                         const __u32 connector[2], const struct dmux_manual_scanout scanout[2]);
int optimux_handoff_submit(struct optimux_handoff_client *, __u32 target,
                           const struct dmux_manual_scanout scanout[2]);
int optimux_handoff_status(struct optimux_handoff_client *, struct dmux_manual_status *);
int optimux_handoff_observe(struct optimux_handoff_client *, struct dmux_manual_observation *);
int optimux_handoff_ack(struct optimux_handoff_client *, const struct dmux_manual_observation *);
int optimux_handoff_reauthorize(struct optimux_handoff_client *, __u32 target,
                                const struct dmux_manual_scanout scanout[2]);
int optimux_handoff_capabilities(struct optimux_handoff_client *, __u64 *features);
int optimux_handoff_unbind(struct optimux_handoff_client *);

#ifdef __cplusplus
}
#endif
#endif
