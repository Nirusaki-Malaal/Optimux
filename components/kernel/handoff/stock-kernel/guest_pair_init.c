#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>

static int load(const char *path)
{
    int fd = open(path, O_RDONLY);
    if (fd < 0) return -1;
    int ret = syscall(SYS_finit_module, fd, "", 0);
    close(fd);
    return ret;
}
int main(void)
{
    setbuf(stdout, NULL); setbuf(stderr, NULL);
    mkdir("/proc", 0755); mkdir("/sys", 0755); mkdir("/dev", 0755);
    mount("proc", "/proc", "proc", 0, NULL);
    mount("sysfs", "/sys", "sysfs", 0, NULL);
    mount("devtmpfs", "/dev", "devtmpfs", 0, NULL);
    int result = -1;
    if (load("/registry.ko") || load("/coordinator.ko") || load("/pair.ko")) {
        perror("load stock coordinator probe"); goto done;
    }
    FILE *status = fopen("/sys/module/optimus_pair_probe/parameters/passed", "r");
    if (!status) goto done;
    int value = fgetc(status); fclose(status);
    if (value != 'Y') goto done;
    const char *modules[] = {"optimus_pair_probe", "drm_handoff", "optimus_registry"};
    for (unsigned int i = 0; i < sizeof(modules)/sizeof(modules[0]); i++) {
        int ret, tries = 0;
        do {
            ret = syscall(SYS_delete_module, modules[i], O_NONBLOCK);
            if (ret && (errno == EWOULDBLOCK || errno == EBUSY)) usleep(50000);
            else break;
        } while (++tries < 20);
        if (ret) { perror("unload stock probe component"); goto done; }
    }
    result = 0;
done:
    printf("STOCK_PAIR_RESULT=%s\n", result ? "fail" : "pass");
    sync(); reboot(RB_POWER_OFF);
    return result ? 1 : 0;
}
