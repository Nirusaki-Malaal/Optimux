#define _GNU_SOURCE
#include <dlfcn.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <errno.h>
#include <stdlib.h>

/* Test-process-only GBM boundary trace. No firmware, KMS or driver controls. */
static int interesting(uint32_t w, uint32_t h, uint32_t format)
{
    return w == 32 && h == 24 && format == UINT32_C(0x34324241);
}
static _Thread_local int in_legacy;

void *gbm_bo_create_with_modifiers(void *device, uint32_t w, uint32_t h,
                                 uint32_t format, const uint64_t *mods, unsigned count)
{
    typedef void *(*fn)(void *, uint32_t, uint32_t, uint32_t, const uint64_t *, unsigned);
    fn original = (fn)dlsym(RTLD_NEXT, "gbm_bo_create_with_modifiers");
    void *bo = original(device, w, h, format, mods, count);
    int saved = errno;
    if (interesting(w,h,format)) fprintf(stderr, "GBM_TRACE modifiers: count=%u first=0x%" PRIx64 " bo=%p errno=%d\n", count, count ? mods[0] : 0, bo, saved);
    errno = saved;
    return bo;
}

void *gbm_bo_create_with_modifiers2(void *device, uint32_t w, uint32_t h,
                                  uint32_t format, const uint64_t *mods, unsigned count, uint32_t flags)
{
    typedef void *(*fn)(void *, uint32_t, uint32_t, uint32_t, const uint64_t *, unsigned, uint32_t);
    fn original = (fn)dlsym(RTLD_NEXT, "gbm_bo_create_with_modifiers2");
    int trace = interesting(w,h,format);
    if (!in_legacy && interesting(w,h,format) && getenv("NIRI_GBM_TRACE_LEGACY_EXPLICIT")) {
        typedef void *(*old_fn)(void *, uint32_t, uint32_t, uint32_t, const uint64_t *, unsigned);
        old_fn old = (old_fn)dlsym(RTLD_NEXT, "gbm_bo_create_with_modifiers");
        in_legacy = 1;
        void *bo = old(device, w, h, format, mods, count);
        in_legacy = 0;
        fprintf(stderr, "GBM_TRACE older explicit API: bo=%p errno=%d\n", bo, errno);
        return bo;
    }
    /* Optional diagnostic experiment, never installed into the compositor. */
    if (interesting(w,h,format) && getenv("NIRI_GBM_TRACE_SCANOUT")) flags |= 1U;
    if (interesting(w,h,format) && getenv("NIRI_GBM_TRACE_LINEAR")) flags |= 16U;
    if (trace && getenv("NIRI_GBM_TRACE_ARGB")) format = UINT32_C(0x34325241);
    void *bo = original(device, w, h, format, mods, count, flags);
    int saved = errno;
    if (trace) fprintf(stderr, "GBM_TRACE modifiers2: format=0x%x flags=0x%x count=%u first=0x%" PRIx64 " bo=%p errno=%d\n", format, flags, count, count ? mods[0] : 0, bo, saved);
    errno = saved;
    return bo;
}

void *gbm_bo_create(void *device, uint32_t w, uint32_t h, uint32_t format, uint32_t flags)
{
    typedef void *(*fn)(void *, uint32_t, uint32_t, uint32_t, uint32_t);
    fn original = (fn)dlsym(RTLD_NEXT, "gbm_bo_create");
    void *bo = original(device, w, h, format, flags);
    int saved = errno;
    if (interesting(w,h,format)) fprintf(stderr, "GBM_TRACE implicit: flags=0x%x bo=%p errno=%d\n", flags, bo, saved);
    errno = saved;
    return bo;
}

uint64_t gbm_bo_get_modifier(void *bo)
{
    typedef uint64_t (*fn)(void *);
    fn original = (fn)dlsym(RTLD_NEXT, "gbm_bo_get_modifier");
    uint64_t modifier = original(bo);
    fprintf(stderr, "GBM_TRACE get_modifier: bo=%p modifier=0x%" PRIx64 "\n", bo, modifier);
    return modifier;
}
