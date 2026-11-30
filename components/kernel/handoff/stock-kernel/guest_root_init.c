#define _GNU_SOURCE
#include <stdio.h>
#include <string.h>
#include <sys/reboot.h>
#include <sys/statfs.h>
#include <sys/utsname.h>
#include <unistd.h>
int main(void)
{
    struct statfs fs;
    struct utsname uts;
    setbuf(stdout,NULL);
    int ok = getpid()==1 && !statfs("/",&fs) && fs.f_type==0xef53;
    if (!uname(&uts)) printf("OPTIMUX_ROOT_KERNEL=%s\n",uts.release);
    printf("OPTIMUX_ROOT_BOOT=%s filesystem=ext4 pid=%d\n",ok?"pass":"fail",getpid());
    sync();reboot(RB_POWER_OFF);
    return ok?0:1;
}
