/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef DMUX_CORE_H
#define DMUX_CORE_H
#include <linux/module.h>
#include <linux/types.h>

struct dmux_group;
struct dmux_tx;
enum dmux_route { DMUX_UNKNOWN, DMUX_A, DMUX_B };
enum dmux_stage {
    DMUX_PREPARE, DMUX_PRE, DMUX_QUIESCE, DMUX_SWITCH,
    DMUX_VERIFY_ROUTE, DMUX_ENABLE, DMUX_POST, DMUX_QUERY, DMUX_PRESENT, DMUX_ABORT,
};
enum dmux_state { DMUX_RUNNING, DMUX_COMMITTED, DMUX_ABORTED, DMUX_ROLLED_BACK, DMUX_HELD };
#define DMUX_PLAN_STAGES 9
struct dmux_request {
    u64 generation;
    enum dmux_route target;
    bool retained_frame;
    void *owner;
};
struct dmux_ticket {
    struct dmux_tx *tx;
    u64 transaction, operation, generation;
};
struct dmux_reply { int status; enum dmux_route route; };
struct dmux_snapshot {
    u64 transaction, operation, generation;
    enum dmux_stage stage;
    enum dmux_state state;
    enum dmux_route route;
    int status;
    bool rollback_used, observer_timed_out, invalidated, done, pins_held;
};
/*
 * Internal trusted paired-driver API, not userspace authorization bits.
 * All entry points/callbacks require process context and may sleep. An IRQ
 * completion must be deferred. Callers hold group references acquired under
 * their lookup lock; destroy consumes only the registration/root reference.
 *
 * validate is side-effect-free and checks both authorities, topology, mode and
 * generation. Each step must also linearize authority/revocation at its driver
 * boundary. get_request retains the real owner/file references before queuing.
 * pin retains both driver-private objects, FBs and PM/device references. Failed
 * pin unwinds partial acquisitions. unpin may drop only extra references whose
 * lifetime rules are satisfied, never a framebuffer still in use without its
 * independent driver-owned reference.
 *
 * A synchronous step return normally proves hardware quiescence even on
 * error. Return -ENOTRECOVERABLE if the software call has returned but the
 * provider cannot prove firmware quiescence and has no completion to wait
 * for. The core holds all pins until reset_safe succeeds, without querying
 * or rolling back. A provider with a pending completion returns -EINPROGRESS,
 * retains a tx reference and completes the ticket after actual quiescence,
 * or reports -ENOTRECOVERABLE if it cannot establish quiescence. Completion
 * cannot report -EINPROGRESS, which does not settle the ticket.
 * Source QUIESCE means drained DMA, not a submitted disable. SWITCH does not
 * enable the destination link. VERIFY_ROUTE reads the physical route before
 * ENABLE (including destination AUX/link work) or POST. QUERY rechecks it
 * before PRESENT, which verifies the expected first frame. ABORT restores
 * and verifies the original source after pre-switch mutations. Both plans
 * require paired-driver validation; structural checks cannot prove PSR/AUX
 * ordering. reset_safe reports an already completed reset/quiescence proof.
 */
struct dmux_ops {
    struct module *owner;
    void (*get_provider)(void *);
    void (*put_provider)(void *);
    void (*get_request)(void *, const struct dmux_request *);
    void (*put_request)(void *, const struct dmux_request *);
    int (*validate)(void *, const struct dmux_request *, enum dmux_route);
    int (*pin)(void *, const struct dmux_request *, void **pins);
    void (*unpin)(void *, void *pins);
    int (*step)(void *, void *pins, const struct dmux_request *, enum dmux_stage,
                enum dmux_route target, const struct dmux_ticket *, struct dmux_reply *);
    int (*reset_safe)(void *, void *pins);
    /* Optional, cannot sleep. Group lock held, no active transaction. */
    bool (*can_destroy)(void *);
    enum dmux_stage plan[2][DMUX_PLAN_STAGES]; /* destination A, destination B */
    bool plan_validated, retained_frame;
};
struct dmux_group *dmux_group_create(const struct dmux_ops *, void *, enum dmux_route, u64);
bool dmux_group_get(struct dmux_group *);
void dmux_group_put(struct dmux_group *);
int dmux_group_destroy(struct dmux_group *); /* -EBUSY leaves ownership intact */
void dmux_invalidate(struct dmux_group *);
int dmux_test_only(struct dmux_group *, const struct dmux_request *);
int dmux_submit(struct dmux_group *, const struct dmux_request *, struct dmux_tx **);
void dmux_tx_get(struct dmux_tx *);
void dmux_tx_put(struct dmux_tx *);
int dmux_complete(const struct dmux_ticket *, const struct dmux_reply *);
int dmux_wait(struct dmux_tx *, unsigned long timeout_jiffies);
void dmux_snapshot(struct dmux_tx *, struct dmux_snapshot *);
int dmux_release_after_reset(struct dmux_group *);
#endif
