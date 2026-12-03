/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef OPTIMUX_TRANSITION_H
#define OPTIMUX_TRANSITION_H
#include <optimux/handoff_client.h>

#ifdef __cplusplus
extern "C" {
#endif

enum optimux_transition_phase {
    OPTIMUX_TRANSITION_IDLE,
    OPTIMUX_TRANSITION_WAITING,
    OPTIMUX_TRANSITION_ADOPT,
    OPTIMUX_TRANSITION_CONFIRM,
    OPTIMUX_TRANSITION_SETTLED,
    OPTIMUX_TRANSITION_HELD,
};

/* Initialize this structure to zero before its first use.
 * The compositor retains both scanouts and excludes ordinary KMS commits until
 * SETTLED. HELD and query errors never grant permission to release them. */
struct optimux_transition {
    struct optimux_handoff_client *client;
    struct dmux_manual_status status;
    struct dmux_manual_observation ticket;
    __u64 previous_transaction;
    __u32 source, target;
    enum optimux_transition_phase phase;
    int ticket_valid, adopted;
};

int optimux_transition_begin(struct optimux_transition *, struct optimux_handoff_client *,
                             __u32 source, __u32 target, const struct dmux_manual_scanout [2]);
int optimux_transition_poll(struct optimux_transition *);
int optimux_transition_adopted(struct optimux_transition *, const struct dmux_manual_observation *);
/* Visibility is supplied explicitly by the caller, never inferred by this API. */
/* Releases a software-adopted ticket without asserting physical visibility.
 * Requires a capability handshake; legacy kernels remain manual-only. */
int optimux_transition_adopted_only(struct optimux_transition *);
int optimux_transition_confirm(struct optimux_transition *, int visible);

#ifdef __cplusplus
}
#endif
#endif
