#!/usr/bin/env python3
"""Exercise the actual i915 publication boundary with explicit driver doubles."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = Path((root / 'source-path.txt').read_text().strip())
driver = source / 'drivers/gpu/drm/i915/display/intel_display.c'
header = driver.with_suffix('.h').read_text()
start = header.index('struct intel_atomic_admission {')
end = header.index('\nint intel_atomic_commit_guarded', start)
types = header[start:end]
code = driver.read_text()
start = code.index('static bool intel_atomic_predecessors_done(')
end = code.index('\nstatic int intel_atomic_commit_impl(', start)
body = code[start:end]
harness = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <errno.h>
struct drm_connector { int unused; };
struct drm_crtc { int mutex; };
struct drm_plane { int mutex; };
struct drm_crtc_commit { bool hw_done; };
struct drm_connector_state { struct drm_crtc_commit *commit; };
struct drm_crtc_state { struct drm_crtc_commit *commit; };
struct drm_plane_state { struct drm_crtc_commit *commit; };
struct drm_atomic_commit {
    struct drm_connector_state conn;
    struct drm_crtc_state crtc;
    struct drm_plane_state plane;
};
struct intel_atomic_state { struct drm_atomic_commit base; };
#define ITER(st, obj, old, i, member) \
    for (i = 0, obj = NULL, old = &(st)->member; i < 1 && !obj; i++)
#define for_each_old_crtc_in_state(st, o, old, i) ITER(st, o, old, i, crtc)
#define for_each_old_connector_in_state(st, o, old, i) ITER(st, o, old, i, conn)
#define for_each_old_plane_in_state(st, o, old, i) ITER(st, o, old, i, plane)
#define drm_modeset_lock_assert_held(lock) ((void)sizeof(lock))
static bool completion_done(bool *done) { return *done; }
static bool guarded;
static int entered, left, swaps, updates, refusal, swap_error;
static int enter(void *data) {
    assert(data && !guarded);
    entered++;
    if (refusal) return refusal;
    guarded = true;
    return 0;
}
static void leave(void *data) {
    assert(data && guarded);
    left++;
    guarded = false;
}
static int drm_atomic_helper_swap_state(struct drm_atomic_commit *s, bool stall) {
    assert(s && stall != guarded);
    swaps++;
    return swap_error;
}
static void intel_atomic_swap_global_state(struct intel_atomic_state *s) {
    assert(s && !guarded);
    updates++;
}
static void intel_dpll_swap_state(struct intel_atomic_state *s) {
    assert(s && !guarded);
    updates++;
}
static void intel_atomic_track_fbs(struct intel_atomic_state *s) {
    assert(s && !guarded);
    updates++;
}
'''
main = r'''
int main(void) {
    struct drm_crtc_commit crtc = {true}, conn = {true}, plane = {true};
    struct intel_atomic_state state = {.base = {{&conn}, {&crtc}, {&plane}}};
    struct intel_atomic_admission guard = {enter, leave, &state};
    bool *completions[] = {&crtc.hw_done, &conn.hw_done, &plane.hw_done};
    for (unsigned i = 0; i < 3; i++) {
        *completions[i] = false;
        assert(intel_atomic_swap_state(&state, &guard) == -EBUSY);
        *completions[i] = true;
    }
    assert(entered == 0 && left == 0 && swaps == 0 && updates == 0);
    refusal = -EACCES;
    assert(intel_atomic_swap_state(&state, &guard) == -EACCES);
    assert(entered == 1 && left == 0 && swaps == 0 && updates == 0);
    refusal = 0;
    swap_error = -EINVAL;
    assert(intel_atomic_swap_state(&state, &guard) == -EINVAL);
    assert(entered == 2 && left == 1 && swaps == 1 && updates == 0 && !guarded);
    swap_error = 0;
    assert(intel_atomic_swap_state(&state, &guard) == 0);
    assert(entered == 3 && left == 2 && swaps == 2 && updates == 3 && !guarded);
    assert(intel_atomic_swap_state(&state, NULL) == 0);
    assert(entered == 3 && left == 2 && swaps == 3 && updates == 6 && !guarded);
    return 0;
}
'''
flags = ['cc', '-std=gnu11', '-Werror', '-Wall', '-Wextra', '-O1', '-g',
         '-fsanitize=address,undefined', '-fno-sanitize-recover=all']
with tempfile.TemporaryDirectory(prefix='intel-admission-') as tmp:
    src = Path(tmp) / 'test.c'
    bin = Path(tmp) / 'test'
    for label, variant in (
        ('actual', body),
        ('ignore-predecessors', body.replace('!intel_atomic_predecessors_done(&state->base)',
                                             'false && !intel_atomic_predecessors_done(&state->base)')),
        ('skip-guard', body.replace('ret = admission->enter(admission->data);', 'ret = 0;')),
    ):
        assert label == 'actual' or variant != body
        src.write_text(harness + types + variant + main)
        subprocess.run(flags + [str(src), '-o', str(bin)], check=True)
        run = subprocess.run([str(bin)], capture_output=True, text=True)
        if label == 'actual':
            assert run.returncode == 0, run.stderr
        else:
            assert run.returncode != 0 and 'Assertion' in run.stderr, (label, run.stderr)
print(json.dumps({'status': 'PASS', 'driver_sha256': hashlib.sha256(code.encode()).hexdigest(),
                  'body_sha256': hashlib.sha256(body.encode()).hexdigest(),
                  'negative_controls': 2,
                  'scope': 'i915 publication source bodies with commit, lock, guard and state-update doubles'}, indent=2))
