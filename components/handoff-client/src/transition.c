/* SPDX-License-Identifier: GPL-2.0-or-later */
#include <optimux/transition.h>
#include <errno.h>
#include <string.h>

static int route_valid(__u32 route)
{
    return route == DMUX_MANUAL_INTEL || route == DMUX_MANUAL_NVIDIA;
}

static int same_ticket(const struct dmux_manual_observation *a,
                       const struct dmux_manual_observation *b)
{
    return a->transaction == b->transaction && a->operation == b->operation &&
        a->generation == b->generation && a->stage == b->stage && a->route == b->route;
}

int optimux_transition_begin(struct optimux_transition *flow, struct optimux_handoff_client *client,
                             __u32 source, __u32 target, const struct dmux_manual_scanout scanout[2])
{
    if (!flow || !client || !scanout || !route_valid(source) || !route_valid(target) || source == target)
        return -EINVAL;
    if (flow->phase != OPTIMUX_TRANSITION_IDLE && flow->phase != OPTIMUX_TRANSITION_SETTLED)
        return -EBUSY;
    struct dmux_manual_status previous = {0};
    int ret = optimux_handoff_status(client, &previous);
    if (ret && ret != -ENODATA)
        return ret;
    if (!ret && (previous.abi != DMUX_MANUAL_ABI || previous.done > 1 || previous.pins_held > 1))
        return -EPROTO;
    if (!ret && (!previous.done || previous.pins_held))
        return -EBUSY;
    if (!ret && (previous.route != source || previous.generation != client->generation))
        return -ESTALE;
    ret = optimux_handoff_submit(client, target, scanout);
    if (ret)
        return ret; /* The kernel only returns submission errors before publication. */
    *flow = (struct optimux_transition){.client = client, .source = source, .target = target,
        .previous_transaction = previous.transaction, .phase = OPTIMUX_TRANSITION_WAITING};
    return 0;
}

int optimux_transition_poll(struct optimux_transition *flow)
{
    if (!flow || !flow->client || flow->phase == OPTIMUX_TRANSITION_IDLE)
        return -EINVAL;
    if (flow->phase == OPTIMUX_TRANSITION_SETTLED)
        return 0;
    struct dmux_manual_status status;
    int ret = optimux_handoff_status(flow->client, &status);
    if (ret)
        return ret;
    if (status.abi != DMUX_MANUAL_ABI || status.done > 1 || status.pins_held > 1)
        return -EPROTO;
    if (!status.transaction || status.transaction == flow->previous_transaction ||
        status.generation != flow->client->generation ||
        (flow->status.transaction && status.transaction != flow->status.transaction))
        return -ESTALE;
    flow->status = status;
    if (flow->ticket_valid && (flow->ticket.transaction != status.transaction ||
        flow->ticket.operation != status.operation || flow->ticket.stage != status.stage ||
        flow->ticket.route != status.route)) {
        flow->ticket_valid = 0;
        flow->adopted = 0;
        flow->phase = OPTIMUX_TRANSITION_WAITING;
    }
    if (status.done) {
        flow->ticket_valid = 0;
        flow->adopted = 0;
        if (status.pins_held || !route_valid(status.route)) {
            flow->phase = OPTIMUX_TRANSITION_HELD;
            return -EOWNERDEAD;
        }
        flow->phase = OPTIMUX_TRANSITION_SETTLED;
        return 0;
    }
    struct dmux_manual_observation ticket;
    ret = optimux_handoff_observe(flow->client, &ticket);
    if (ret == -ENODATA) {
        flow->ticket_valid = 0;
        flow->adopted = 0;
        flow->phase = OPTIMUX_TRANSITION_WAITING;
        return 0;
    }
    if (ret)
        return ret;
    if (ticket.abi != DMUX_MANUAL_ABI || ticket.flags)
        return -EPROTO;
    if (ticket.generation != status.generation || ticket.transaction != status.transaction ||
        ticket.operation != status.operation || ticket.stage != status.stage ||
        ticket.route != status.route || !route_valid(ticket.route))
        return -ESTALE;
    if (!flow->ticket_valid || !same_ticket(&flow->ticket, &ticket)) {
        flow->ticket = ticket;
        flow->ticket_valid = 1;
        flow->adopted = 0;
        flow->phase = OPTIMUX_TRANSITION_ADOPT;
    }
    return 0;
}

int optimux_transition_adopted(struct optimux_transition *flow,
                               const struct dmux_manual_observation *ticket)
{
    if (!flow || !ticket || !flow->ticket_valid || !same_ticket(&flow->ticket, ticket))
        return -ESTALE;
    if (flow->phase != OPTIMUX_TRANSITION_ADOPT)
        return -EINVAL;
    flow->adopted = 1;
    flow->phase = OPTIMUX_TRANSITION_CONFIRM;
    return 0;
}

int optimux_transition_confirm(struct optimux_transition *flow, int visible)
{
    if (!flow || !flow->ticket_valid || (visible != 0 && visible != 1))
        return -EINVAL;
    if (visible && (!flow->adopted || flow->phase != OPTIMUX_TRANSITION_CONFIRM))
        return -EAGAIN;
    struct dmux_manual_observation ticket = flow->ticket;
    ticket.flags = visible ? DMUX_MANUAL_ADOPTED | DMUX_MANUAL_VISIBLE : DMUX_MANUAL_NOT_VISIBLE;
    int ret = optimux_handoff_ack(flow->client, &ticket);
    if (!ret) {
        flow->ticket_valid = 0;
        flow->adopted = 0;
        flow->phase = OPTIMUX_TRANSITION_WAITING;
    }
    return ret;
}

int optimux_transition_adopted_only(struct optimux_transition *flow)
{
    if (!flow || !flow->client || !flow->ticket_valid || !flow->adopted || flow->phase != OPTIMUX_TRANSITION_CONFIRM)
        return -EAGAIN;
    __u64 features = 0;
    int ret = optimux_handoff_capabilities(flow->client, &features);
    if (ret) return ret;
    if (!(features & DMUX_MANUAL_CAP_SOFTWARE_ADOPTION)) return -EOPNOTSUPP;
    struct dmux_manual_observation ticket = flow->ticket;
    ticket.flags = DMUX_MANUAL_ADOPTED;
    ret = optimux_handoff_ack(flow->client, &ticket);
    if (!ret) {
        flow->ticket_valid = 0;
        flow->adopted = 0;
        flow->phase = OPTIMUX_TRANSITION_WAITING;
    }
    return ret;
}
