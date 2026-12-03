/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Ioctl responses are doubled. Descriptor ownership uses real Linux files. */
#include <optimux/handoff_client.h>
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <string.h>
#include <unistd.h>

static int master[2], calls, fail_with;
static unsigned long last;
static __u64 generation = 41;

int __wrap_ioctl(int fd, unsigned long command, ...)
{
    assert(fd >= 0);
    va_list args;
    va_start(args, command);
    void *data = va_arg(args, void *);
    va_end(args);
    if (command == DMUX_MANUAL_CAPABILITIES) {
        struct dmux_manual_capabilities *caps = data;
        assert(caps->abi == DMUX_MANUAL_ABI && !caps->features);
        caps->features = DMUX_MANUAL_CAP_SOFTWARE_ADOPTION;
        return 0;
    }
    const struct dmux_manual_unbind *base = data;
    assert(base->abi == DMUX_MANUAL_ABI);
    assert(base->drm_fd[0] == master[0] && base->drm_fd[1] == master[1]);
    calls++;
    last = command;
    if (fail_with) {
        errno = fail_with;
        return -1;
    }
    if (command == DMUX_MANUAL_SUBMIT || command == DMUX_MANUAL_REAUTHORIZE) {
        const struct dmux_manual_request *request = data;
        assert(request->generation == generation);
        assert(request->target == DMUX_MANUAL_NVIDIA);
        assert(request->scanout[0].framebuffer_id == 100);
        assert(request->scanout[1].framebuffer_id == 200);
        for (unsigned i = 0; i < 4; i++) assert(request->reserved[i] == 0);
    } else if (command == DMUX_MANUAL_BIND) {
        const struct dmux_manual_bind *request = data;
        assert(request->generation == generation && request->padding == 0);
        assert(request->connector_id[0] == 11 && request->connector_id[1] == 22);
    } else if (command == DMUX_MANUAL_STATUS) {
        struct dmux_manual_status *result = data;
        result->transaction = 12;
        result->operation = 8;
        result->route = DMUX_MANUAL_NVIDIA;
        result->pins_held = 1;
        result->stage = 8;
        result->generation = generation;
    } else if (command == DMUX_MANUAL_OBSERVE) {
        struct dmux_manual_observation *result = data;
        result->transaction = 12;
        result->operation = 8;
        result->stage = 8;
        result->route = DMUX_MANUAL_NVIDIA;
    } else if (command == DMUX_MANUAL_ACK) {
        const struct dmux_manual_observation *request = data;
        assert(request->transaction == 12 && request->operation == 8);
        assert(request->stage == 8 && request->generation == generation);
        if (request->flags != DMUX_MANUAL_ADOPTED && request->flags != (DMUX_MANUAL_ADOPTED | DMUX_MANUAL_VISIBLE) && request->flags != DMUX_MANUAL_NOT_VISIBLE) {
            errno = EINVAL;
            return -1;
        }
    }
    return 0;
}

int main(void)
{
    _Static_assert(sizeof(struct dmux_manual_request) == 208, "request ABI changed");
    _Static_assert(sizeof(struct dmux_manual_observation) == 64, "observation ABI changed");
    assert(pipe(master) == 0);
    struct optimux_handoff_client client;
    assert(optimux_handoff_open(&client, "/does/not/exist", master, generation) == -ENOENT);
    assert(client.fd == -1);
    assert(optimux_handoff_open(&client, "/dev/null", master, 0) == -EINVAL);
    assert(optimux_handoff_open(&client, "/dev/null", master, generation) == 0);
    struct dmux_manual_scanout scanout[2] = {{.framebuffer_id = 100}, {.framebuffer_id = 200}};
    __u32 connectors[2] = {11, 22};
    assert(optimux_handoff_bind(&client, 0x2000, connectors, scanout) == 0);
    assert(last == DMUX_MANUAL_BIND);
    assert(optimux_handoff_submit(&client, DMUX_MANUAL_NVIDIA, scanout) == 0);
    assert(optimux_handoff_reauthorize(&client, DMUX_MANUAL_NVIDIA, scanout) == 0);
    assert(last == DMUX_MANUAL_REAUTHORIZE);
    struct dmux_manual_status status = {0};
    assert(optimux_handoff_status(&client, &status) == 0);
    assert(status.transaction == 12 && status.pins_held == 1);
    struct dmux_manual_observation observation;
    assert(optimux_handoff_observe(&client, &observation) == 0);
    assert(observation.flags == 0);
    observation.flags = DMUX_MANUAL_ADOPTED;
    assert(optimux_handoff_ack(&client, &observation) == 0);
    observation.flags = DMUX_MANUAL_ADOPTED | DMUX_MANUAL_VISIBLE;
    assert(optimux_handoff_ack(&client, &observation) == 0);
    observation.generation++;
    int count = calls;
    assert(optimux_handoff_ack(&client, &observation) == -ESTALE && calls == count);
    fail_with = EINTR;
    assert(optimux_handoff_submit(&client, DMUX_MANUAL_NVIDIA, scanout) == -EINTR);
    assert(calls == count + 1);
    fail_with = EBUSY;
    assert(optimux_handoff_unbind(&client) == -EBUSY);
    assert(client.fd >= 0);
    fail_with = 0;
    __u64 features = 0;
    assert(optimux_handoff_capabilities(&client,&features) == 0);
    assert(features & DMUX_MANUAL_CAP_SOFTWARE_ADOPTION);
    optimux_handoff_close(&client);
    optimux_handoff_close(&client);
    assert(fcntl(master[0], F_GETFD) >= 0 && fcntl(master[1], F_GETFD) >= 0);
    assert(optimux_handoff_status(&client, &status) == -ENOTCONN);
    close(master[0]);
    close(master[1]);
    return 0;
}
