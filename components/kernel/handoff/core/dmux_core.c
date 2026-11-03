// SPDX-License-Identifier: GPL-2.0-only
#include <linux/completion.h>
#include <linux/err.h>
#include <linux/kref.h>
#include <linux/mutex.h>
#include <linux/slab.h>
#include <linux/workqueue.h>
#include "dmux_core.h"

struct dmux_group {
    struct kref ref;
    struct mutex lock;
    struct workqueue_struct *wq;
    struct dmux_ops ops;
    void *provider;
    struct dmux_tx *active;
    u64 generation, transaction, operation;
    enum dmux_route route;
    bool disabled, destroying, releasing;
};
struct dmux_tx {
    struct kref ref;
    struct dmux_group *group;
    struct work_struct work;
    struct completion finished, operation_done;
    struct dmux_request request;
    struct dmux_snapshot result;
    struct dmux_reply completion;
    void *pins;
    enum dmux_route initial;
    bool op_open, op_completed, mutated, switched, protocol_fault, finalizing;
};
static bool route_known(enum dmux_route route)
{
    return route == DMUX_A || route == DMUX_B;
}
static bool plan_valid(const enum dmux_stage *plan)
{
    unsigned int seen = 0, i;
    int pos[DMUX_PLAN_STAGES];

    for (i = 0; i < DMUX_PLAN_STAGES; i++) {
        if ((unsigned int)plan[i] >= DMUX_PLAN_STAGES || (seen & BIT(plan[i])))
            return false;
        seen |= BIT(plan[i]);
        pos[plan[i]] = i;
    }
    return pos[DMUX_PREPARE] < pos[DMUX_SWITCH] &&
           pos[DMUX_PRE] < pos[DMUX_SWITCH] &&
           pos[DMUX_QUIESCE] < pos[DMUX_SWITCH] &&
           pos[DMUX_SWITCH] < pos[DMUX_VERIFY_ROUTE] &&
           pos[DMUX_VERIFY_ROUTE] < pos[DMUX_ENABLE] &&
           pos[DMUX_VERIFY_ROUTE] < pos[DMUX_POST] &&
           pos[DMUX_ENABLE] < pos[DMUX_QUERY] &&
           pos[DMUX_POST] < pos[DMUX_QUERY] &&
           pos[DMUX_QUERY] < pos[DMUX_PRESENT] &&
           pos[DMUX_PRESENT] == DMUX_PLAN_STAGES - 1;
}
static void group_free(struct kref *ref)
{
    struct dmux_group *g = container_of(ref, struct dmux_group, ref);

    WARN_ON(g->wq || g->active);
    g->ops.put_provider(g->provider);
    kfree(g);
    module_put(THIS_MODULE);
}
bool dmux_group_get(struct dmux_group *g)
{
    if (!try_module_get(g->ops.owner))
        return false;
    kref_get(&g->ref);
    return true;
}
EXPORT_SYMBOL_GPL(dmux_group_get);
void dmux_group_put(struct dmux_group *g)
{
    struct module *owner = g->ops.owner;

    kref_put(&g->ref, group_free);
    module_put(owner);
}
EXPORT_SYMBOL_GPL(dmux_group_put);
static void tx_free(struct kref *ref)
{
    struct dmux_tx *tx = container_of(ref, struct dmux_tx, ref);
    struct dmux_group *g = tx->group;

    WARN_ON(tx->pins || tx->op_open);
    g->ops.put_request(g->provider, &tx->request);
    kfree(tx);
    dmux_group_put(g);
}
void dmux_tx_get(struct dmux_tx *tx) { kref_get(&tx->ref); }
EXPORT_SYMBOL_GPL(dmux_tx_get);
void dmux_tx_put(struct dmux_tx *tx) { kref_put(&tx->ref, tx_free); }
EXPORT_SYMBOL_GPL(dmux_tx_put);

struct dmux_group *dmux_group_create(const struct dmux_ops *ops, void *provider,
                                    enum dmux_route initial, u64 generation)
{
    struct dmux_group *g;

    if (!ops || !ops->get_provider || !ops->put_provider ||
        !ops->get_request || !ops->put_request || !ops->validate ||
        !ops->pin || !ops->unpin || !ops->step || !ops->reset_safe ||
        !ops->plan_validated || !route_known(initial) || !generation ||
        !plan_valid(ops->plan[0]) || !plan_valid(ops->plan[1]))
        return ERR_PTR(-EINVAL);
    if (!try_module_get(THIS_MODULE))
        return ERR_PTR(-ENODEV);
    g = kzalloc(sizeof(*g), GFP_KERNEL);
    if (!g) {
        module_put(THIS_MODULE);
        return ERR_PTR(-ENOMEM);
    }
    g->ops = *ops;
    g->provider = provider;
    ops->get_provider(provider);
    g->wq = alloc_ordered_workqueue("dmux", WQ_MEM_RECLAIM);
    if (!g->wq) {
        ops->put_provider(provider);
        module_put(THIS_MODULE);
        kfree(g);
        return ERR_PTR(-ENOMEM);
    }
    kref_init(&g->ref);
    mutex_init(&g->lock);
    g->generation = generation;
    g->route = initial;
    return g;
}
EXPORT_SYMBOL_GPL(dmux_group_create);
int dmux_group_destroy(struct dmux_group *g)
{
    mutex_lock(&g->lock);
    if (g->active || g->releasing || g->destroying ||
        (g->ops.can_destroy && !g->ops.can_destroy(g->provider))) {
        mutex_unlock(&g->lock);
        return -EBUSY;
    }
    g->destroying = true;
    mutex_unlock(&g->lock);
    /* Root reference survives until the worker returns. Never destroy this
     * queue from a tx destructor running inside the queue itself.
     */
    destroy_workqueue(g->wq);
    g->wq = NULL;
    /* Registration does not self-pin the provider module: its module_exit
     * must be able to unregister an idle group. External refs/transactions
     * pin it through dmux_group_get/put instead.
     */
    kref_put(&g->ref, group_free);
    return 0;
}
EXPORT_SYMBOL_GPL(dmux_group_destroy);
void dmux_invalidate(struct dmux_group *g)
{
    mutex_lock(&g->lock);
    g->disabled = true;
    if (g->generation != U64_MAX)
        g->generation++;
    if (g->active && !g->active->finalizing)
        g->active->result.invalidated = true;
    mutex_unlock(&g->lock);
}
EXPORT_SYMBOL_GPL(dmux_invalidate);
static int admission_locked(struct dmux_group *g, const struct dmux_request *r)
{
    if (!r || !route_known(r->target))
        return -EINVAL;
    if (g->destroying || g->disabled)
        return -ENODEV;
    if (r->generation != g->generation)
        return -ESTALE;
    if (g->active)
        return -EBUSY;
    if (r->target == g->route)
        return -EALREADY;
    if (r->retained_frame && !g->ops.retained_frame)
        return -EOPNOTSUPP;
    return 0;
}
int dmux_test_only(struct dmux_group *g, const struct dmux_request *r)
{
    int ret;

    mutex_lock(&g->lock);
    ret = admission_locked(g, r);
    mutex_unlock(&g->lock);
    if (!ret)
        ret = g->ops.validate(g->provider, r, r->target);
    if (!ret) {
        mutex_lock(&g->lock);
        ret = admission_locked(g, r);
        mutex_unlock(&g->lock);
    }
    return ret;
}
EXPORT_SYMBOL_GPL(dmux_test_only);
static int still_valid(struct dmux_tx *tx, enum dmux_route target)
{
    struct dmux_group *g = tx->group;
    int ret;

    mutex_lock(&g->lock);
    ret = (g->disabled || tx->request.generation != g->generation) ? -ESTALE : 0;
    mutex_unlock(&g->lock);
    if (!ret)
        ret = g->ops.validate(g->provider, &tx->request, target);
    return ret;
}
int dmux_complete(const struct dmux_ticket *ticket, const struct dmux_reply *reply)
{
    struct dmux_tx *tx;
    struct dmux_group *g;
    int ret = 0;

    if (!ticket || !ticket->tx || !reply ||
        reply->status > 0 || reply->status == -EINPROGRESS)
        return -EINVAL;
    tx = ticket->tx;
    g = tx->group;
    mutex_lock(&g->lock);
    if (g->active != tx || ticket->transaction != tx->result.transaction ||
        ticket->generation != tx->request.generation ||
        ticket->operation != tx->result.operation)
        ret = -ESTALE;
    else if (tx->op_completed)
        ret = -EALREADY;
    else if (!tx->op_open)
        ret = -ESTALE;
    else {
        tx->completion = *reply;
        tx->op_completed = true;
        /* Publish and signal as one locked operation. A delayed signal from
         * this ticket must never wake a later operation after reinit.
         */
        complete(&tx->operation_done);
    }
    mutex_unlock(&g->lock);
    return ret;
}
EXPORT_SYMBOL_GPL(dmux_complete);
static int operation(struct dmux_tx *tx, enum dmux_stage stage,
                     enum dmux_route target, enum dmux_route *route)
{
    struct dmux_group *g = tx->group;
    struct dmux_ticket ticket;
    struct dmux_reply reply = { .route = DMUX_UNKNOWN };
    int ret;
    bool reads_route = stage == DMUX_VERIFY_ROUTE || stage == DMUX_QUERY;

    reinit_completion(&tx->operation_done);
    mutex_lock(&g->lock);
    if (g->operation == U64_MAX) {
        mutex_unlock(&g->lock);
        return -EOVERFLOW;
    }
    tx->result.operation = ++g->operation;
    tx->result.stage = stage;
    if (stage == DMUX_SWITCH)
        tx->result.route = DMUX_UNKNOWN;
    tx->op_open = true;
    tx->op_completed = false;
    ticket = (struct dmux_ticket) { tx, tx->result.transaction,
                                  tx->result.operation, tx->request.generation };
    mutex_unlock(&g->lock);
    ret = g->ops.step(g->provider, tx->pins, &tx->request, stage,
                      target, &ticket, &reply);
    if (ret == -EINPROGRESS) {
        wait_for_completion(&tx->operation_done);
        mutex_lock(&g->lock);
        reply = tx->completion;
        ret = reply.status;
        tx->op_open = false;
        mutex_unlock(&g->lock);
    } else {
        mutex_lock(&g->lock);
        if (tx->op_completed || ret > 0) {
            ret = -EPROTO;
            tx->protocol_fault = true;
        }
        /* Close admission in the same critical section as the callback
         * check, so a concurrent callback cannot slip past that check.
         */
        tx->op_open = false;
        mutex_unlock(&g->lock);
    }
    if (!ret && reads_route && !route_known(reply.route))
        ret = -EIO;
    if (!ret && reads_route) {
        mutex_lock(&g->lock);
        tx->result.route = reply.route;
        mutex_unlock(&g->lock);
    }
    if (!ret && route)
        *route = reply.route;
    return ret;
}
static int execute_plan(struct dmux_tx *tx, enum dmux_route target)
{
    struct dmux_group *g = tx->group;
    const enum dmux_stage *plan = g->ops.plan[target - DMUX_A];
    enum dmux_route observed;
    unsigned int i;
    int ret;

    for (i = 0; i < DMUX_PLAN_STAGES; i++) {
        ret = still_valid(tx, target);
        if (ret)
            return ret;
        if (plan[i] == DMUX_PRE || plan[i] == DMUX_QUIESCE)
            tx->mutated = true;
        if (plan[i] == DMUX_SWITCH) {
            tx->mutated = true;
            tx->switched = true;
        }
        ret = operation(tx, plan[i], target, &observed);
        if (ret)
            return ret;
        if ((plan[i] == DMUX_VERIFY_ROUTE || plan[i] == DMUX_QUERY) &&
            observed != target)
            return -EIO;
    }
    /* Invalidation or authority loss while PRESENT was outstanding must not
     * be reported as a committed transaction after that operation completes.
     */
    return still_valid(tx, target);
}
static void finish(struct dmux_tx *tx, enum dmux_state state, int status,
                   enum dmux_route route, bool release)
{
    struct dmux_group *g = tx->group;
    bool unpin;

    mutex_lock(&g->lock);
    /* Commit and invalidation share one linearization point. Validation in
     * execute_plan alone leaves a check-to-finish window. Invalidation after
     * this point disables the group but does not undo a completed transaction.
     */
    if (release && (state == DMUX_COMMITTED || state == DMUX_ROLLED_BACK) &&
        (g->disabled || tx->request.generation != g->generation)) {
        state = DMUX_HELD;
        status = -ESTALE;
        route = DMUX_UNKNOWN;
        release = false;
    }
    tx->finalizing = true;
    unpin = release && tx->result.pins_held;
    mutex_unlock(&g->lock);
    if (unpin)
        g->ops.unpin(g->provider, tx->pins);
    mutex_lock(&g->lock);
    if (release) {
        tx->pins = NULL;
        tx->result.pins_held = false;
        g->active = NULL;
        g->route = route;
    } else {
        g->disabled = true;
    }
    tx->result.state = state;
    tx->result.status = status;
    tx->result.route = route;
    tx->result.done = true;
    mutex_unlock(&g->lock);
    complete_all(&tx->finished);
    if (release)
        dmux_tx_put(tx);
}
static void transaction_work(struct work_struct *work)
{
    struct dmux_tx *tx = container_of(work, struct dmux_tx, work);
    struct dmux_group *g = tx->group;
    enum dmux_route route = tx->initial;
    void *pins = NULL;
    int ret, error;

    ret = still_valid(tx, tx->request.target);
    if (!ret)
        ret = g->ops.pin(g->provider, &tx->request, &pins);
    if (ret) {
        finish(tx, DMUX_ABORTED, ret, route, true);
        goto out;
    }
    mutex_lock(&g->lock);
    tx->pins = pins;
    tx->result.pins_held = true;
    mutex_unlock(&g->lock);
    ret = execute_plan(tx, tx->request.target);
    if (!ret) {
        finish(tx, DMUX_COMMITTED, 0, tx->request.target, true);
        goto out;
    }
    error = ret;
    /* Missing hardware quiescence forbids both recovery commands and
     * reference release, even after the software provider has returned.
     */
    if (tx->protocol_fault || error == -ENOTRECOVERABLE)
        goto held;
    if (!tx->mutated) {
        finish(tx, DMUX_ABORTED, error, route, true);
        goto out;
    }
    if (still_valid(tx, tx->request.target))
        goto held;
    if (tx->switched) {
        ret = operation(tx, DMUX_QUERY, tx->request.target, &route);
        if (ret)
            goto held;
    }
    if (route == tx->initial) {
        ret = operation(tx, DMUX_ABORT, tx->initial, NULL);
        if (ret)
            goto held;
        finish(tx, DMUX_ABORTED, error, route, true);
    } else {
        mutex_lock(&g->lock);
        tx->result.rollback_used = true;
        mutex_unlock(&g->lock);
        ret = execute_plan(tx, tx->initial);
        if (ret)
            goto held;
        finish(tx, DMUX_ROLLED_BACK, error, tx->initial, true);
    }
    goto out;
held:
    finish(tx, DMUX_HELD, error, DMUX_UNKNOWN, false);
out:
    dmux_tx_put(tx);
}
int dmux_submit(struct dmux_group *g, const struct dmux_request *r, struct dmux_tx **out)
{
    struct dmux_tx *tx;
    int ret;

    if (!out)
        return -EINVAL;
    *out = NULL;
    tx = kzalloc(sizeof(*tx), GFP_KERNEL);
    if (!tx)
        return -ENOMEM;
    mutex_lock(&g->lock);
    ret = admission_locked(g, r);
    if (!ret && g->transaction == U64_MAX)
        ret = -EOVERFLOW;
    if (ret) {
        mutex_unlock(&g->lock);
        kfree(tx);
        return ret;
    }
    if (!dmux_group_get(g)) {
        mutex_unlock(&g->lock);
        kfree(tx);
        return -ENODEV;
    }
    tx->request = *r;
    tx->group = g;
    tx->initial = g->route;
    kref_init(&tx->ref);
    init_completion(&tx->finished);
    init_completion(&tx->operation_done);
    INIT_WORK(&tx->work, transaction_work);
    tx->result = (struct dmux_snapshot) {
        .transaction = ++g->transaction, .generation = r->generation,
        .state = DMUX_RUNNING, .route = g->route,
    };
    g->active = tx;
    dmux_tx_get(tx); /* group active reference */
    dmux_tx_get(tx); /* worker reference */
    mutex_unlock(&g->lock);
    /* No provider callback runs under the group lock. The active reservation
     * prevents teardown while request references are retained and work queued.
     */
    g->ops.get_request(g->provider, &tx->request);
    queue_work(g->wq, &tx->work);
    *out = tx;
    return 0;
}
EXPORT_SYMBOL_GPL(dmux_submit);
int dmux_wait(struct dmux_tx *tx, unsigned long timeout)
{
    if (wait_for_completion_timeout(&tx->finished, timeout))
        return 0;
    mutex_lock(&tx->group->lock);
    tx->result.observer_timed_out = true;
    mutex_unlock(&tx->group->lock);
    return -ETIMEDOUT;
}
EXPORT_SYMBOL_GPL(dmux_wait);
void dmux_snapshot(struct dmux_tx *tx, struct dmux_snapshot *result)
{
    mutex_lock(&tx->group->lock);
    *result = tx->result;
    mutex_unlock(&tx->group->lock);
}
EXPORT_SYMBOL_GPL(dmux_snapshot);
int dmux_release_after_reset(struct dmux_group *g)
{
    struct dmux_tx *tx;
    int ret;

    mutex_lock(&g->lock);
    tx = g->active;
    if (!tx || !tx->result.done || tx->result.state != DMUX_HELD || g->releasing) {
        mutex_unlock(&g->lock);
        return -EBUSY;
    }
    g->releasing = true;
    mutex_unlock(&g->lock);
    ret = g->ops.reset_safe(g->provider, tx->pins);
    if (!ret)
        g->ops.unpin(g->provider, tx->pins);
    mutex_lock(&g->lock);
    g->releasing = false;
    if (!ret) {
        tx->pins = NULL;
        tx->result.pins_held = false;
        g->active = NULL;
        g->route = DMUX_UNKNOWN;
    }
    mutex_unlock(&g->lock);
    if (!ret)
        dmux_tx_put(tx);
    return ret;
}
EXPORT_SYMBOL_GPL(dmux_release_after_reset);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Experimental display handoff core; no hardware provider or UAPI");
