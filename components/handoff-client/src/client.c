/* SPDX-License-Identifier: GPL-2.0-or-later */
#include <optimux/handoff_client.h>
#include <errno.h>
#include <fcntl.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

static int call(struct optimux_handoff_client *client, unsigned long command, void *request)
{
    if (!client || client->fd < 0)
        return -ENOTCONN;
    return ioctl(client->fd, command, request) < 0 ? -errno : 0;
}

int optimux_handoff_open(struct optimux_handoff_client *client, const char *path,
                         const int drm_fd[2], __u64 generation)
{
    if (!client)
        return -EINVAL;
    *client = (struct optimux_handoff_client){.fd = -1};
    if (!drm_fd || drm_fd[0] < 0 || drm_fd[1] < 0 || drm_fd[0] == drm_fd[1] || !generation)
        return -EINVAL;
    for (int i = 0; i < 2; ++i)
        if (fcntl(drm_fd[i], F_GETFD) < 0)
            return -errno;
    int fd = open(path ? path : "/dev/dmux-manual", O_RDWR | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0)
        return -errno;
    *client = (struct optimux_handoff_client){.fd = fd,
        .drm_fd = {drm_fd[0], drm_fd[1]}, .generation = generation};
    return 0;
}

void optimux_handoff_close(struct optimux_handoff_client *client)
{
    if (client && client->fd >= 0) {
        close(client->fd);
        client->fd = -1;
    }
}

int optimux_handoff_bind(struct optimux_handoff_client *client, __u32 display,
                         const __u32 connector[2], const struct dmux_manual_scanout scanout[2])
{
    if (!client || !connector || !scanout || !display || !connector[0] || !connector[1])
        return -EINVAL;
    struct dmux_manual_bind request = {.abi = DMUX_MANUAL_ABI, .display = display,
        .drm_fd = {client->drm_fd[0], client->drm_fd[1]}, .generation = client->generation,
        .connector_id = {connector[0], connector[1]}};
    memcpy(request.scanout, scanout, sizeof(request.scanout));
    return call(client, DMUX_MANUAL_BIND, &request);
}

static int route_request(struct optimux_handoff_client *client, unsigned long command,
                         __u32 target, const struct dmux_manual_scanout scanout[2])
{
    if (!client || !scanout || (target != DMUX_MANUAL_INTEL && target != DMUX_MANUAL_NVIDIA))
        return -EINVAL;
    struct dmux_manual_request request = {.abi = DMUX_MANUAL_ABI, .target = target,
        .drm_fd = {client->drm_fd[0], client->drm_fd[1]}, .generation = client->generation};
    memcpy(request.scanout, scanout, sizeof(request.scanout));
    return call(client, command, &request);
}

int optimux_handoff_submit(struct optimux_handoff_client *client, __u32 target,
                           const struct dmux_manual_scanout scanout[2])
{
    return route_request(client, DMUX_MANUAL_SUBMIT, target, scanout);
}

int optimux_handoff_reauthorize(struct optimux_handoff_client *client, __u32 target,
                                const struct dmux_manual_scanout scanout[2])
{
    return route_request(client, DMUX_MANUAL_REAUTHORIZE, target, scanout);
}

int optimux_handoff_status(struct optimux_handoff_client *client, struct dmux_manual_status *status)
{
    if (!client || !status)
        return -EINVAL;
    struct dmux_manual_status request = {.abi = DMUX_MANUAL_ABI,
        .drm_fd = {client->drm_fd[0], client->drm_fd[1]}};
    int ret = call(client, DMUX_MANUAL_STATUS, &request);
    if (!ret)
        *status = request;
    return ret;
}

int optimux_handoff_observe(struct optimux_handoff_client *client, struct dmux_manual_observation *observation)
{
    if (!client || !observation)
        return -EINVAL;
    struct dmux_manual_observation request = {.abi = DMUX_MANUAL_ABI,
        .drm_fd = {client->drm_fd[0], client->drm_fd[1]}, .generation = client->generation};
    int ret = call(client, DMUX_MANUAL_OBSERVE, &request);
    if (!ret)
        *observation = request;
    return ret;
}

int optimux_handoff_ack(struct optimux_handoff_client *client, const struct dmux_manual_observation *observation)
{
    if (!client || !observation || observation->generation != client->generation)
        return -ESTALE;
    struct dmux_manual_observation request = *observation;
    request.abi = DMUX_MANUAL_ABI;
    request.drm_fd[0] = client->drm_fd[0];
    request.drm_fd[1] = client->drm_fd[1];
    return call(client, DMUX_MANUAL_ACK, &request);
}

int optimux_handoff_unbind(struct optimux_handoff_client *client)
{
    if (!client)
        return -EINVAL;
    struct dmux_manual_unbind request = {.abi = DMUX_MANUAL_ABI,
        .drm_fd = {client->drm_fd[0], client->drm_fd[1]}};
    return call(client, DMUX_MANUAL_UNBIND, &request);
}

int optimux_handoff_capabilities(struct optimux_handoff_client *client, __u64 *features)
{
    if (!features) return -EINVAL;
    struct dmux_manual_capabilities caps = {.abi = DMUX_MANUAL_ABI};
    int ret = call(client, DMUX_MANUAL_CAPABILITIES, &caps);
    if (ret == -ENOTTY) { *features = 0; return 0; }
    if (ret) return ret;
    if (caps.abi != DMUX_MANUAL_ABI || caps.reserved || caps.padding[0] || caps.padding[1])
        return -EPROTO;
    *features = caps.features;
    return 0;
}
