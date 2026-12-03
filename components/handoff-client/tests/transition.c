/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Real transport and transition code; only kernel ioctl responses are doubled. */
#include <optimux/transition.h>
#include <assert.h>
#include <errno.h>
#include <stdarg.h>
#include <unistd.h>
#include <string.h>

static struct dmux_manual_status kernel;
static struct dmux_manual_observation pending;
static int pending_valid, submits, acknowledgements, submit_error, query_error, ack_error;
static __u32 ack_flags;
static int legacy_caps;

int __wrap_ioctl(int fd, unsigned long command, ...)
{
    assert(fd >= 0);
    va_list args;
    va_start(args, command);
    void *request = va_arg(args, void *);
    va_end(args);
    if (command == DMUX_MANUAL_CAPABILITIES) {
        if (legacy_caps) { errno = ENOTTY; return -1; }
        struct dmux_manual_capabilities *caps = request;
        caps->features = DMUX_MANUAL_CAP_SOFTWARE_ADOPTION;
        return 0;
    }
    if (command == DMUX_MANUAL_SUBMIT) {
        submits++;
        if (submit_error) { errno = submit_error; return -1; }
        kernel = (struct dmux_manual_status){.abi = DMUX_MANUAL_ABI, .transaction = 10, .operation = 1, .generation = 41};
        return 0;
    }
    if (command == DMUX_MANUAL_STATUS) {
        if (query_error) { errno = query_error; return -1; }
        if (!kernel.transaction) { errno = ENODATA; return -1; }
        *(struct dmux_manual_status *)request = kernel;
        return 0;
    }
    if (command == DMUX_MANUAL_OBSERVE) {
        if (!pending_valid) { errno = ENODATA; return -1; }
        *(struct dmux_manual_observation *)request = pending;
        return 0;
    }
    if (command == DMUX_MANUAL_ACK) {
        const struct dmux_manual_observation *ack = request;
        acknowledgements++;
        if (ack_error) { errno = ack_error; return -1; }
        assert(pending_valid);
        assert(ack->transaction == pending.transaction && ack->operation == pending.operation);
        assert(ack->generation == pending.generation && ack->route == pending.route && ack->stage == pending.stage);
        ack_flags = ack->flags;
        pending_valid = 0;
        return 0;
    }
    assert(0 && "unexpected ioctl");
    return -1;
}

static void ticket(__u32 route, __u64 operation, __u32 stage)
{
    kernel.operation = operation; kernel.route = route; kernel.stage = stage;
    pending = (struct dmux_manual_observation){.abi=DMUX_MANUAL_ABI,.transaction=10,.operation=operation,.stage=stage,.route=route,.generation=41};
    pending_valid = 1;
}

int main(void)
{
    int masters[2]; assert(pipe(masters) == 0);
    struct optimux_handoff_client client;
    assert(optimux_handoff_open(&client,"/dev/null",masters,41) == 0);
    struct dmux_manual_scanout scanout[2] = {{0},{0}};
    struct optimux_transition flow = {0};
    assert(optimux_transition_begin(&flow,&client,1,1,scanout) == -EINVAL);
    submit_error = EBUSY;
    assert(optimux_transition_begin(&flow,&client,1,2,scanout) == -EBUSY);
    assert(flow.phase == OPTIMUX_TRANSITION_IDLE);
    submit_error = 0;
    assert(optimux_transition_begin(&flow,&client,1,2,scanout) == 0);
    int count = submits;
    assert(optimux_transition_begin(&flow,&client,1,2,scanout) == -EBUSY && submits == count);
    assert(optimux_transition_poll(&flow) == 0);
    assert(flow.phase == OPTIMUX_TRANSITION_WAITING);
    ticket(2,8,8);
    assert(optimux_transition_poll(&flow) == 0);
    assert(flow.phase == OPTIMUX_TRANSITION_ADOPT && acknowledgements == 0);
    assert(optimux_transition_confirm(&flow,1) == -EAGAIN && acknowledgements == 0);
    struct dmux_manual_observation stale = flow.ticket; stale.operation--;
    assert(optimux_transition_adopted(&flow,&stale) == -ESTALE);
    assert(optimux_transition_adopted(&flow,&flow.ticket) == 0);
    assert(optimux_transition_poll(&flow) == 0 && flow.phase == OPTIMUX_TRANSITION_CONFIRM);
    assert(acknowledgements == 0); /* Polling never manufactures visibility. */
    legacy_caps = 1;
    assert(optimux_transition_adopted_only(&flow) == -EOPNOTSUPP);
    assert(acknowledgements == 0 && flow.ticket_valid);
    legacy_caps = 0;
    ack_error = ESTALE;
    assert(optimux_transition_confirm(&flow,1) == -ESTALE && flow.ticket_valid);
    ack_error = 0;
    assert(optimux_transition_confirm(&flow,1) == 0);
    assert(ack_flags == (DMUX_MANUAL_ADOPTED | DMUX_MANUAL_VISIBLE));
    assert(flow.phase == OPTIMUX_TRANSITION_WAITING);
    kernel.done=1; kernel.pins_held=1;
    assert(optimux_transition_poll(&flow) == -EOWNERDEAD && flow.phase == OPTIMUX_TRANSITION_HELD);
    kernel.pins_held=0;
    assert(optimux_transition_poll(&flow) == 0 && flow.phase == OPTIMUX_TRANSITION_SETTLED);
    kernel=(struct dmux_manual_status){0};
    assert(optimux_transition_begin(&flow,&client,2,1,scanout) == 0);
    ticket(1,8,8);
    assert(optimux_transition_poll(&flow) == 0);
    assert(optimux_transition_confirm(&flow,0) == 0 && ack_flags == DMUX_MANUAL_NOT_VISIBLE);
    ticket(2,9,9); /* Rejected target produces a distinct restored-source ticket. */
    assert(optimux_transition_poll(&flow) == 0 && flow.phase == OPTIMUX_TRANSITION_ADOPT);
    assert(optimux_transition_adopted(&flow,&flow.ticket) == 0);
    assert(optimux_transition_adopted_only(&flow) == 0);
    assert(ack_flags == DMUX_MANUAL_ADOPTED);
    assert(!(ack_flags & DMUX_MANUAL_VISIBLE));
    kernel.done=1; kernel.error=-ENOMSG; kernel.pins_held=0;
    assert(optimux_transition_poll(&flow) == 0 && flow.status.route == 2 && flow.status.error == -ENOMSG);
    kernel=(struct dmux_manual_status){0};
    assert(optimux_transition_begin(&flow,&client,1,2,scanout) == 0);
    ticket(2,8,8); pending.generation++;
    assert(optimux_transition_poll(&flow) == -ESTALE && !flow.ticket_valid);
    pending.generation--; query_error=EACCES;
    assert(optimux_transition_poll(&flow) == -EACCES);
    assert(flow.phase != OPTIMUX_TRANSITION_SETTLED);
    query_error=0; kernel.transaction=11;
    assert(optimux_transition_poll(&flow) == -ESTALE);
    kernel.transaction=10; kernel.done=2;
    assert(optimux_transition_poll(&flow) == -EPROTO);
    kernel.done=0;
    assert(optimux_transition_poll(&flow) == 0);
    assert(optimux_transition_adopted(&flow,&flow.ticket) == 0);
    kernel.operation=9; pending_valid=0;
    assert(optimux_transition_poll(&flow) == 0 && !flow.ticket_valid);
    assert(optimux_transition_confirm(&flow,1) == -EINVAL);
    assert(submits == 4); /* Failed calls and polls never resubmit. */
    optimux_handoff_close(&client); close(masters[0]); close(masters[1]);
    return 0;
}
