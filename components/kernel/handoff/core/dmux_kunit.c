// SPDX-License-Identifier: GPL-2.0-only
#include <kunit/test.h>
#include <linux/completion.h>
#include <linux/err.h>
#include <linux/kthread.h>
#include <linux/slab.h>
#include "dmux_core.h"

/* Real kernel worker/lifetime tests; only the paired hardware provider is fake. */
struct fake {
    struct dmux_group *group;
    struct dmux_tx *tx;
    struct completion entered;
    struct dmux_ticket ticket;
    atomic_t providers, requests, pins, calls[DMUX_ABORT + 1];
    atomic_t route, authorized, reset_proven;
    int async_stage, fail_stage, fail_count;
    bool inline_complete, synchronous_conflict, positive_return, null_pins;
    bool unresolved_switch, route_stays_source, deny_destroy;
};
static void provider_get(void *p) { atomic_inc(&((struct fake *)p)->providers); }
static void provider_put(void *p) { atomic_dec(&((struct fake *)p)->providers); }
static void request_get(void *p, const struct dmux_request *r)
{
    atomic_inc(&((struct fake *)p)->requests);
}
static void request_put(void *p, const struct dmux_request *r)
{
    atomic_dec(&((struct fake *)p)->requests);
}
static int validate(void *p, const struct dmux_request *r, enum dmux_route target)
{
    return atomic_read(&((struct fake *)p)->authorized) ? 0 : -EACCES;
}
static int pin(void *p, const struct dmux_request *r, void **pins)
{
    atomic_inc(&((struct fake *)p)->pins);
    *pins = ((struct fake *)p)->null_pins ? NULL : p;
    return 0;
}
static void unpin(void *p, void *pins) { atomic_dec(&((struct fake *)p)->pins); }
static int reset_safe(void *p, void *pins)
{
    return atomic_read(&((struct fake *)p)->reset_proven) ? 0 : -EBUSY;
}
static int step(void *p, void *pins, const struct dmux_request *r,
                enum dmux_stage stage, enum dmux_route target,
                const struct dmux_ticket *ticket, struct dmux_reply *reply)
{
    struct fake *f = p;

    atomic_inc(&f->calls[stage]);
    if (stage == DMUX_SWITCH && !f->route_stays_source)
        atomic_set(&f->route, target);
    reply->route = atomic_read(&f->route);
    if (stage == f->async_stage) {
        f->ticket = *ticket;
        dmux_tx_get(ticket->tx); /* provider's asynchronous lifetime reference */
        if (f->inline_complete) {
            dmux_complete(ticket, reply);
            dmux_tx_put(ticket->tx);
        }
        complete(&f->entered);
        return f->synchronous_conflict ? 0 : -EINPROGRESS;
    }
    if (f->unresolved_switch && stage == DMUX_SWITCH)
        return -ENOTRECOVERABLE;
    if (f->positive_return)
        return 1;
    if (stage == f->fail_stage && f->fail_count > 0) {
        f->fail_count--;
        return -EIO;
    }
    return 0;
}
static bool can_destroy(void *data)
{
    return !((struct fake *)data)->deny_destroy;
}

static struct dmux_ops fake_ops(void)
{
    struct dmux_ops ops = {
        .get_provider = provider_get, .put_provider = provider_put,
        .get_request = request_get, .put_request = request_put,
        .validate = validate, .pin = pin, .unpin = unpin,
        .step = step, .reset_safe = reset_safe, .can_destroy = can_destroy,
        .plan_validated = true, .retained_frame = true,
        .plan = {
            {DMUX_PREPARE, DMUX_PRE, DMUX_QUIESCE, DMUX_SWITCH,
             DMUX_VERIFY_ROUTE, DMUX_ENABLE, DMUX_POST, DMUX_QUERY, DMUX_PRESENT},
            {DMUX_PREPARE, DMUX_PRE, DMUX_QUIESCE, DMUX_SWITCH,
             DMUX_VERIFY_ROUTE, DMUX_ENABLE, DMUX_POST, DMUX_QUERY, DMUX_PRESENT},
        },
    };
    return ops;
}
static int init(struct kunit *test)
{
    struct dmux_ops ops = fake_ops();
    struct fake *f = kzalloc(sizeof(*f), GFP_KERNEL);

    if (!f)
        return -ENOMEM;
    test->priv = f;
    init_completion(&f->entered);
    f->async_stage = f->fail_stage = -1;
    atomic_set(&f->authorized, 1);
    atomic_set(&f->route, DMUX_A);
    f->group = dmux_group_create(&ops, f, DMUX_A, 1);
    if (IS_ERR(f->group)) {
        int ret = PTR_ERR(f->group);
        kfree(f);
        return ret;
    }
    return 0;
}
static void exit_test(struct kunit *test)
{
    struct fake *f = test->priv;
    struct dmux_snapshot s;
    int ret;

    /* Never free a provider while a worker might still reference it. Failure
     * cleanup leaks in this isolated test kernel rather than manufacture UAF.
     */
    if (f->tx) {
        if (completion_done(&f->entered) && !f->inline_complete) {
            struct dmux_reply reply = { .route = atomic_read(&f->route) };
            dmux_complete(&f->ticket, &reply);
            dmux_tx_put(f->ticket.tx);
            f->inline_complete = true;
        }
        ret = dmux_wait(f->tx, msecs_to_jiffies(2000));
        KUNIT_EXPECT_EQ(test, ret, 0);
        if (ret)
            return;
        dmux_snapshot(f->tx, &s);
        if (s.state == DMUX_HELD && s.pins_held) {
            atomic_set(&f->reset_proven, 1);
            KUNIT_EXPECT_EQ(test, dmux_release_after_reset(f->group), 0);
        }
        dmux_tx_put(f->tx);
    }
    ret = dmux_group_destroy(f->group);
    KUNIT_EXPECT_EQ(test, ret, 0);
    if (ret)
        return;
    KUNIT_EXPECT_EQ(test, atomic_read(&f->providers), 0);
    KUNIT_EXPECT_EQ(test, atomic_read(&f->requests), 0);
    KUNIT_EXPECT_EQ(test, atomic_read(&f->pins), 0);
    kfree(f);
}
static void submit(struct kunit *test)
{
    struct fake *f = test->priv;
    struct dmux_request r = { .generation = 1, .target = DMUX_B };
    KUNIT_ASSERT_EQ(test, dmux_submit(f->group, &r, &f->tx), 0);
}
static struct dmux_snapshot wait_result(struct kunit *test)
{
    struct fake *f = test->priv;
    struct dmux_snapshot s = {};
    KUNIT_EXPECT_EQ(test, dmux_wait(f->tx, msecs_to_jiffies(2000)), 0);
    dmux_snapshot(f->tx, &s);
    return s;
}
static void admission_is_pure(struct kunit *test)
{
    struct fake *f = test->priv;
    struct dmux_request r = { .generation = 1, .target = DMUX_B };
    struct dmux_ops ops = fake_ops();
    struct dmux_group *g;
    int i;

    KUNIT_EXPECT_EQ(test, dmux_test_only(f->group, &r), 0);
    atomic_set(&f->authorized, 0);
    KUNIT_EXPECT_EQ(test, dmux_test_only(f->group, &r), -EACCES);
    KUNIT_EXPECT_EQ(test, atomic_read(&f->pins), 0);
    for (i = 0; i <= DMUX_ABORT; i++)
        KUNIT_EXPECT_EQ(test, atomic_read(&f->calls[i]), 0);
    ops.plan[0][0] = DMUX_SWITCH; /* duplicate and missing prepare */
    g = dmux_group_create(&ops, f, DMUX_A, 1);
    KUNIT_EXPECT_TRUE(test, IS_ERR(g));
    KUNIT_EXPECT_EQ(test, PTR_ERR(g), -EINVAL);
    KUNIT_EXPECT_EQ(test, atomic_read(&f->providers), 1);

    ops = fake_ops();
    swap(ops.plan[0][4], ops.plan[0][5]); /* enable before route observation */
    g = dmux_group_create(&ops, f, DMUX_A, 1);
    KUNIT_EXPECT_TRUE(test, IS_ERR(g));
    KUNIT_EXPECT_EQ(test, PTR_ERR(g), -EINVAL);
}
static void wrong_route_prevents_enable_and_post(struct kunit *test)
{
    struct fake *f = test->priv;
    struct dmux_snapshot s;

    f->route_stays_source = true;
    submit(test);
    s = wait_result(test);
    KUNIT_EXPECT_EQ(test, s.state, DMUX_ABORTED);
    KUNIT_EXPECT_EQ(test, s.route, DMUX_A);
    KUNIT_EXPECT_EQ(test, atomic_read(&f->calls[DMUX_VERIFY_ROUTE]), 1);
    KUNIT_EXPECT_EQ(test, atomic_read(&f->calls[DMUX_ENABLE]), 0);
    KUNIT_EXPECT_EQ(test, atomic_read(&f->calls[DMUX_POST]), 0);
    KUNIT_EXPECT_EQ(test, atomic_read(&f->calls[DMUX_PRESENT]), 0);
}
static void commit_both_directions(struct kunit *test)
{
    struct fake *f = test->priv;
    struct dmux_request r = { .generation = 1, .target = DMUX_A };
    struct dmux_snapshot first, second;

    submit(test);
    first = wait_result(test);
    KUNIT_EXPECT_EQ(test, first.state, DMUX_COMMITTED);
    KUNIT_EXPECT_EQ(test, first.route, DMUX_B);
    KUNIT_EXPECT_FALSE(test, first.pins_held);
    dmux_tx_put(f->tx);
    f->tx = NULL;
    KUNIT_ASSERT_EQ(test, dmux_submit(f->group, &r, &f->tx), 0);
    second = wait_result(test);
    KUNIT_EXPECT_EQ(test, second.state, DMUX_COMMITTED);
    KUNIT_EXPECT_EQ(test, second.route, DMUX_A);
    KUNIT_EXPECT_GT(test, second.transaction, first.transaction);
    KUNIT_EXPECT_GT(test, second.operation, first.operation);
}
static void pending_timeout_and_stale_tickets(struct kunit *test)
{
    struct fake *f = test->priv;
    struct dmux_ticket bad;
    struct dmux_reply reply = { .route = DMUX_B };
    struct dmux_snapshot s;
    struct dmux_tx *other;
    struct dmux_request r = { .generation = 1, .target = DMUX_B };

    f->async_stage = DMUX_SWITCH;
    submit(test);
    KUNIT_ASSERT_NE(test, wait_for_completion_timeout(&f->entered, HZ), 0UL);
    KUNIT_EXPECT_EQ(test, dmux_wait(f->tx, 1), -ETIMEDOUT);
    dmux_snapshot(f->tx, &s);
    KUNIT_EXPECT_EQ(test, s.route, DMUX_UNKNOWN);
    KUNIT_EXPECT_TRUE(test, s.pins_held);
    KUNIT_EXPECT_FALSE(test, s.done);
    KUNIT_EXPECT_EQ(test, dmux_group_destroy(f->group), -EBUSY);
    KUNIT_EXPECT_EQ(test, dmux_submit(f->group, &r, &other), -EBUSY);
    KUNIT_EXPECT_EQ(test, dmux_release_after_reset(f->group), -EBUSY);
    bad = f->ticket;
    bad.operation++;
    KUNIT_EXPECT_EQ(test, dmux_complete(&bad, &reply), -ESTALE);
    bad = f->ticket;
    bad.generation++;
    KUNIT_EXPECT_EQ(test, dmux_complete(&bad, &reply), -ESTALE);
    bad = f->ticket;
    bad.transaction++;
    KUNIT_EXPECT_EQ(test, dmux_complete(&bad, &reply), -ESTALE);
    reply.status = -EINPROGRESS;
    KUNIT_EXPECT_EQ(test, dmux_complete(&f->ticket, &reply), -EINVAL);
    KUNIT_EXPECT_EQ(test, dmux_wait(f->tx, 1), -ETIMEDOUT);
    KUNIT_EXPECT_EQ(test, atomic_read(&f->calls[DMUX_VERIFY_ROUTE]), 0);
    reply.status = 0;
    KUNIT_ASSERT_EQ(test, dmux_complete(&f->ticket, &reply), 0);
    dmux_tx_put(f->ticket.tx);
    f->inline_complete = true; /* cleanup must not drop ticket twice */
    s = wait_result(test);
    KUNIT_EXPECT_EQ(test, s.state, DMUX_COMMITTED);
    KUNIT_EXPECT_TRUE(test, s.observer_timed_out);
    KUNIT_EXPECT_FALSE(test, s.pins_held);
}
static void invalidate_while_pending(struct kunit *test)
{
    struct fake *f = test->priv;
    struct dmux_reply reply = { .route = DMUX_B };
    struct dmux_snapshot s;

    f->async_stage = DMUX_SWITCH;
    submit(test);
    KUNIT_ASSERT_NE(test, wait_for_completion_timeout(&f->entered, HZ), 0UL);
    dmux_invalidate(f->group);
    KUNIT_ASSERT_EQ(test, dmux_complete(&f->ticket, &reply), 0);
    dmux_tx_put(f->ticket.tx);
    f->inline_complete = true;
    s = wait_result(test);
    KUNIT_EXPECT_EQ(test, s.state, DMUX_HELD);
    KUNIT_EXPECT_TRUE(test, s.invalidated);
    KUNIT_EXPECT_TRUE(test, s.pins_held);
    KUNIT_EXPECT_EQ(test, atomic_read(&f->calls[DMUX_ENABLE]), 0);
    KUNIT_EXPECT_EQ(test, atomic_read(&f->calls[DMUX_QUERY]), 0);
    KUNIT_EXPECT_EQ(test, dmux_release_after_reset(f->group), -EBUSY);
}
static void invalidate_during_final_present(struct kunit *test)
{
    struct fake *f = test->priv;
    struct dmux_reply reply = { .route = DMUX_B };
    struct dmux_snapshot s;

    f->async_stage = DMUX_PRESENT;
    submit(test);
    KUNIT_ASSERT_NE(test, wait_for_completion_timeout(&f->entered, HZ), 0UL);
    dmux_invalidate(f->group);
    KUNIT_ASSERT_EQ(test, dmux_complete(&f->ticket, &reply), 0);
    dmux_tx_put(f->ticket.tx);
    f->inline_complete = true;
    s = wait_result(test);
    KUNIT_EXPECT_EQ(test, s.state, DMUX_HELD);
    KUNIT_EXPECT_EQ(test, s.status, -ESTALE);
    KUNIT_EXPECT_TRUE(test, s.pins_held);
    KUNIT_EXPECT_FALSE(test, s.rollback_used);
    KUNIT_EXPECT_EQ(test, atomic_read(&f->calls[DMUX_SWITCH]), 1);
}
static void authority_revoked_while_pending(struct kunit *test)
{
    struct fake *f = test->priv;
    struct dmux_reply reply = { .route = DMUX_B };
    struct dmux_snapshot s;

    f->async_stage = DMUX_SWITCH;
    submit(test);
    KUNIT_ASSERT_NE(test, wait_for_completion_timeout(&f->entered, HZ), 0UL);
    atomic_set(&f->authorized, 0);
    KUNIT_ASSERT_EQ(test, dmux_complete(&f->ticket, &reply), 0);
    dmux_tx_put(f->ticket.tx);
    f->inline_complete = true;
    s = wait_result(test);
    KUNIT_EXPECT_EQ(test, s.state, DMUX_HELD);
    KUNIT_EXPECT_EQ(test, s.status, -EACCES);
    KUNIT_EXPECT_EQ(test, atomic_read(&f->calls[DMUX_ENABLE]), 0);
}
static void caller_reference_dropped_while_pending(struct kunit *test)
{
    struct fake *f = test->priv;
    struct dmux_reply reply = { .route = DMUX_B };
    struct dmux_tx *observer;
    struct dmux_snapshot s;

    f->async_stage = DMUX_SWITCH;
    submit(test);
    KUNIT_ASSERT_NE(test, wait_for_completion_timeout(&f->entered, HZ), 0UL);
    dmux_tx_put(f->tx);
    f->tx = NULL;
    KUNIT_EXPECT_EQ(test, atomic_read(&f->requests), 1);
    KUNIT_EXPECT_EQ(test, atomic_read(&f->pins), 1);
    /* A new observer obtains a reference from the still-owned provider ticket. */
    observer = f->ticket.tx;
    dmux_tx_get(observer);
    f->tx = observer;
    KUNIT_ASSERT_EQ(test, dmux_complete(&f->ticket, &reply), 0);
    dmux_tx_put(f->ticket.tx);
    f->inline_complete = true;
    s = wait_result(test);
    KUNIT_EXPECT_EQ(test, s.state, DMUX_COMMITTED);
}
struct competing_completion {
    struct dmux_ticket ticket;
    struct completion *start;
    struct completion done;
    int result;
};
static int completion_thread(void *data)
{
    struct competing_completion *c = data;
    struct dmux_reply reply = { .route = DMUX_B };
    wait_for_completion(c->start);
    c->result = dmux_complete(&c->ticket, &reply);
    dmux_tx_put(c->ticket.tx);
    complete(&c->done);
    /* Keep task_struct alive until the test joins using kthread_stop. */
    for (;;) {
        set_current_state(TASK_INTERRUPTIBLE);
        if (kthread_should_stop())
            break;
        schedule();
    }
    __set_current_state(TASK_RUNNING);
    return 0;
}
static void duplicate_completion_threads(struct kunit *test)
{
    struct fake *f = test->priv;
    struct completion start;
    struct competing_completion c[2];
    struct task_struct *threads[2];
    struct dmux_snapshot s;
    int i;

    f->async_stage = DMUX_SWITCH;
    submit(test);
    KUNIT_ASSERT_NE(test, wait_for_completion_timeout(&f->entered, HZ), 0UL);
    init_completion(&start);
    for (i = 0; i < 2; i++) {
        c[i].ticket = f->ticket;
        c[i].start = &start;
        init_completion(&c[i].done);
        dmux_tx_get(c[i].ticket.tx);
        threads[i] = kthread_run(completion_thread, &c[i], "dmux-complete");
        if (IS_ERR(threads[i])) {
            dmux_tx_put(c[i].ticket.tx);
            complete_all(&start);
            if (i) {
                wait_for_completion(&c[0].done);
                kthread_stop(threads[0]);
            }
            KUNIT_FAIL(test, "cannot create completion thread");
            return;
        }
    }
    complete_all(&start);
    for (i = 0; i < 2; i++) {
        wait_for_completion(&c[i].done);
        kthread_stop(threads[i]);
    }
    KUNIT_EXPECT_EQ(test, (c[0].result == 0) + (c[1].result == 0), 1);
    for (i = 0; i < 2; i++)
        KUNIT_EXPECT_TRUE(test, c[i].result == 0 || c[i].result == -EALREADY ||
                                c[i].result == -ESTALE);
    dmux_tx_put(f->ticket.tx);
    f->inline_complete = true;
    s = wait_result(test);
    KUNIT_EXPECT_EQ(test, s.state, DMUX_COMMITTED);
}
static void inline_async_completion(struct kunit *test)
{
    struct fake *f = test->priv;
    struct dmux_snapshot s;
    f->async_stage = DMUX_SWITCH;
    f->inline_complete = true;
    submit(test);
    s = wait_result(test);
    KUNIT_EXPECT_EQ(test, s.state, DMUX_COMMITTED);
}
static void conflicting_completion_holds(struct kunit *test)
{
    struct fake *f = test->priv;
    struct dmux_snapshot s;
    f->async_stage = DMUX_PREPARE;
    f->inline_complete = true;
    f->synchronous_conflict = true;
    submit(test);
    s = wait_result(test);
    KUNIT_EXPECT_EQ(test, s.state, DMUX_HELD);
    KUNIT_EXPECT_EQ(test, s.status, -EPROTO);
    KUNIT_EXPECT_TRUE(test, s.pins_held);
    KUNIT_EXPECT_EQ(test, atomic_read(&f->calls[DMUX_PRE]), 0);
    KUNIT_EXPECT_EQ(test, atomic_read(&f->calls[DMUX_ABORT]), 0);
}
static void unresolved_switch_holds_until_proven_reset(struct kunit *test)
{
    struct fake *f = test->priv;
    struct dmux_snapshot s;

    f->unresolved_switch = true;
    submit(test);
    s = wait_result(test);
    KUNIT_EXPECT_EQ(test, s.state, DMUX_HELD);
    KUNIT_EXPECT_EQ(test, s.status, -ENOTRECOVERABLE);
    KUNIT_EXPECT_EQ(test, s.route, DMUX_UNKNOWN);
    KUNIT_EXPECT_TRUE(test, s.pins_held);
    KUNIT_EXPECT_FALSE(test, s.rollback_used);
    KUNIT_EXPECT_EQ(test, atomic_read(&f->calls[DMUX_SWITCH]), 1);
    KUNIT_EXPECT_EQ(test, atomic_read(&f->calls[DMUX_ENABLE]), 0);
    KUNIT_EXPECT_EQ(test, atomic_read(&f->calls[DMUX_QUERY]), 0);
    KUNIT_EXPECT_EQ(test, atomic_read(&f->calls[DMUX_ABORT]), 0);
    KUNIT_EXPECT_EQ(test, dmux_release_after_reset(f->group), -EBUSY);
    KUNIT_EXPECT_EQ(test, atomic_read(&f->pins), 1);
    atomic_set(&f->reset_proven, 1);
    KUNIT_EXPECT_EQ(test, dmux_release_after_reset(f->group), 0);
    KUNIT_EXPECT_EQ(test, atomic_read(&f->pins), 0);
}
static void invalid_positive_return_holds(struct kunit *test)
{
    struct fake *f = test->priv;
    struct dmux_snapshot s;
    f->positive_return = true;
    submit(test);
    s = wait_result(test);
    KUNIT_EXPECT_EQ(test, s.state, DMUX_HELD);
    KUNIT_EXPECT_EQ(test, s.status, -EPROTO);
    KUNIT_EXPECT_EQ(test, atomic_read(&f->calls[DMUX_ABORT]), 0);
}
static void null_pin_cookie_is_balanced(struct kunit *test)
{
    struct fake *f = test->priv;
    struct dmux_snapshot s;
    f->null_pins = true;
    submit(test);
    s = wait_result(test);
    KUNIT_EXPECT_EQ(test, s.state, DMUX_COMMITTED);
    KUNIT_EXPECT_EQ(test, atomic_read(&f->pins), 0);
}
static void rollback_is_bounded(struct kunit *test)
{
    struct fake *f = test->priv;
    struct dmux_snapshot s;
    f->fail_stage = DMUX_SWITCH;
    f->fail_count = 2;
    submit(test);
    s = wait_result(test);
    KUNIT_EXPECT_EQ(test, s.state, DMUX_HELD);
    KUNIT_EXPECT_TRUE(test, s.rollback_used);
    KUNIT_EXPECT_TRUE(test, s.pins_held);
    KUNIT_EXPECT_EQ(test, atomic_read(&f->calls[DMUX_SWITCH]), 2);
}
static void failure_each_phase(struct kunit *test)
{
    struct fake *f = test->priv;
    struct dmux_snapshot s;
    struct dmux_ops ops = fake_ops();
    int stage;

    for (stage = 0; stage < DMUX_PLAN_STAGES; stage++) {
        /* Fresh group each time, since successful rollback returns route A. */
        f->fail_stage = stage;
        f->fail_count = 1;
        submit(test);
        s = wait_result(test);
        KUNIT_EXPECT_EQ_MSG(test, s.status, -EIO, "stage %d", stage);
        KUNIT_EXPECT_EQ_MSG(test, s.route, DMUX_A, "stage %d", stage);
        KUNIT_EXPECT_FALSE(test, s.pins_held);
        KUNIT_EXPECT_EQ(test, s.state,
                        stage < DMUX_SWITCH ? DMUX_ABORTED : DMUX_ROLLED_BACK);
        dmux_tx_put(f->tx);
        f->tx = NULL;
        KUNIT_ASSERT_EQ(test, dmux_group_destroy(f->group), 0);
        f->group = dmux_group_create(&ops, f, DMUX_A, 1);
        KUNIT_ASSERT_FALSE(test, IS_ERR(f->group));
    }
}
static void idle_provider_can_keep_registration(struct kunit *test)
{
    struct fake *f = test->priv;

    f->deny_destroy = true;
    KUNIT_EXPECT_EQ(test, dmux_group_destroy(f->group), -EBUSY);
    KUNIT_EXPECT_EQ(test, atomic_read(&f->providers), 1);
    f->deny_destroy = false;
    submit(test);
    KUNIT_EXPECT_EQ(test, wait_result(test).state, DMUX_COMMITTED);
}

static struct kunit_case cases[] = {
    KUNIT_CASE(admission_is_pure), KUNIT_CASE(commit_both_directions),
    KUNIT_CASE(idle_provider_can_keep_registration),
    KUNIT_CASE(wrong_route_prevents_enable_and_post),
    KUNIT_CASE(pending_timeout_and_stale_tickets),
    KUNIT_CASE(invalidate_while_pending),
    KUNIT_CASE(invalidate_during_final_present),
    KUNIT_CASE(authority_revoked_while_pending),
    KUNIT_CASE(caller_reference_dropped_while_pending),
    KUNIT_CASE(inline_async_completion),
    KUNIT_CASE(duplicate_completion_threads),
    KUNIT_CASE(conflicting_completion_holds),
    KUNIT_CASE(unresolved_switch_holds_until_proven_reset),
    KUNIT_CASE(invalid_positive_return_holds), KUNIT_CASE(rollback_is_bounded),
    KUNIT_CASE(null_pin_cookie_is_balanced),
    KUNIT_CASE(failure_each_phase), {}
};
static struct kunit_suite suite = {
    .name = "dmux-core", .init = init, .exit = exit_test, .test_cases = cases,
};
kunit_test_suite(suite);
MODULE_LICENSE("GPL");
