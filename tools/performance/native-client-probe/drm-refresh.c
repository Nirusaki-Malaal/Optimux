/* Passive CRTC sequence sampling; no master acquisition, atomic commit or MUX write. */
#include <xf86drm.h>
#include <xf86drmMode.h>
#include <drm.h>
#include <fcntl.h>
#include <stdio.h>
#include <unistd.h>
#include <errno.h>
#include <string.h>
#include <time.h>
#include <stdint.h>
static int64_t clock_ns(clockid_t id) {
    struct timespec ts;
    clock_gettime(id, &ts);
    return (int64_t)ts.tv_sec * 1000000000LL + ts.tv_nsec;
}
int main(int argc, char **argv) {
    if (argc != 2) { fprintf(stderr,"usage: %s /dev/dri/cardN\n",argv[0]); return 2; }
    int fd=open(argv[1],O_RDWR|O_CLOEXEC);
    if(fd<0) { perror("open");return 1; }
    drmModeRes *res=drmModeGetResources(fd);
    if(!res) { perror("resources");close(fd);return 1; }
    int observed=0;
    for(int i=0;i<res->count_crtcs;i++) {
        struct drm_crtc_get_sequence first={.crtc_id=res->crtcs[i]}, last;
        if(drmIoctl(fd,DRM_IOCTL_CRTC_GET_SEQUENCE,&first)<0 || !first.active) continue;
        int64_t mono_now = clock_ns(CLOCK_MONOTONIC);
        int64_t raw_now = clock_ns(CLOCK_MONOTONIC_RAW);
        printf("{\"crtc\":%u,\"monotonic_minus_raw_ns\":%lld,"
               "\"sequence_age_monotonic_ns\":%lld,\"sequence_age_raw_ns\":%lld}\n",
               first.crtc_id, (long long)(mono_now-raw_now),
               (long long)(mono_now-first.sequence_ns),
               (long long)(raw_now-first.sequence_ns));
        last=first;
        unsigned samples=0;
        for(int j=0;j<200;j++) {
            usleep(10000);
            struct drm_crtc_get_sequence next={.crtc_id=first.crtc_id};
            if(drmIoctl(fd,DRM_IOCTL_CRTC_GET_SEQUENCE,&next)<0 || !next.active) break;
            if(next.sequence!=last.sequence) samples++;
            last=next;
        }
        long long elapsed=last.sequence_ns-first.sequence_ns;
        unsigned long long frames=last.sequence-first.sequence;
        if(elapsed<=0 || frames==0) {
            fprintf(stderr,"CRTC %u: no valid sequence/timestamp advancement\n",first.crtc_id);continue;
        }
        printf("{\"crtc_id\":%u,\"sequence_delta\":%llu,\"driver_elapsed_ns\":%lld,\"refresh_hz\":%.3f,\"sampled_advances\":%u,\"measures_rendered_fps\":false}\n",
            first.crtc_id,frames,elapsed,1e9*(double)frames/(double)elapsed,samples);
        observed++;
    }
    drmModeFreeResources(res);close(fd);
    if(!observed) fprintf(stderr,"No active CRTC with supported sequence sampling: %s\n",strerror(errno));
    return observed ? 0 : 1;
}
