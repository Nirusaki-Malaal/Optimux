#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>

#define SET_MASTER _IO('d',0x1e)
#define DROP_MASTER _IO('d',0x1f)

static int status(unsigned long long *epoch,int *valid,int *aba,int *registry,int *file)
{
    FILE *f=fopen("/sys/module/optimus_authority_probe/parameters/status","r");
    if (!f)return -1;
    int n=fscanf(f,"%llu %d %d %d %d",epoch,valid,aba,registry,file);fclose(f);
    return n==5?0:-1;
}
int main(void)
{
    setbuf(stdout,NULL);setbuf(stderr,NULL);
    mkdir("/proc",0755);mkdir("/sys",0755);mkdir("/dev",0755);
    mount("proc","/proc","proc",0,NULL);mount("sysfs","/sys","sysfs",0,NULL);mount("devtmpfs","/dev","devtmpfs",0,NULL);
    int fd=open("/registry.ko",O_RDONLY),rc=-1;
    if(fd<0 || syscall(SYS_finit_module,fd,"",0)) {perror("load registry");goto done;}
    close(fd);
    fd=open("/probe.ko",O_RDONLY);
    if(fd<0 || syscall(SYS_finit_module,fd,"",0)) {perror("load probe");goto done;}
    close(fd);
    fd=open("/dev/dri/card0",O_RDWR);
    if(fd<0) {perror("open virtual DRM device");goto done;}
    unsigned long long a,b,c;int valid,aba,registry,file;
    if(status(&a,&valid,&aba,&registry,&file) || !valid || aba || !registry)goto close;
    if(ioctl(fd,DROP_MASTER,0) || status(&b,&valid,&aba,&registry,&file) || valid || b<=a || !file)goto close;
    if(ioctl(fd,SET_MASTER,0) || status(&c,&valid,&aba,&registry,&file) || valid || !aba || c<=b || !registry || !file)goto close;
    printf("STOCK_AUTH_EPOCHS=%llu,%llu,%llu\n",a,b,c);
    printf("STOCK_REGISTRY_RESULT=pass\n");
    rc=0;
close:
    close(fd);
    if(syscall(SYS_delete_module,"optimus_authority_probe",0)) {perror("unload probe");rc=-1;}
    if(syscall(SYS_delete_module,"optimus_registry",0)) {perror("unload registry");rc=-1;}
done:
    printf("STOCK_AUTH_RESULT=%s\n",rc?"fail":"pass");
    sync();reboot(RB_POWER_OFF);
    return rc?1:0;
}
