/* SPDX-License-Identifier: MIT
 * Release-pinned diagnostic only. Never a compositor or MUX switching backend.
 */
#define _GNU_SOURCE
#include <ctype.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>
#include "nv-ioctl.h"
#include "nv_escape.h"
#include "nvos.h"
#include "class/cl0000.h"
#include "class/cl0080.h"
#include "class/cl0073.h"
#include "ctrl/ctrl0000/ctrl0000gpu.h"
#include "ctrl/ctrl0073/ctrl0073system.h"
#include "ctrl/ctrl0073/ctrl0073specific.h"
#include "ctrl/ctrl0073/ctrl0073dfp.h"

static size_t read_size(NvU32 cmd, int display)
{
    if (!display) {
        switch (cmd) {
        case NV0000_CTRL_CMD_GPU_GET_ATTACHED_IDS: return sizeof(NV0000_CTRL_GPU_GET_ATTACHED_IDS_PARAMS);
        case NV0000_CTRL_CMD_GPU_GET_ID_INFO_V2: return sizeof(NV0000_CTRL_GPU_GET_ID_INFO_V2_PARAMS);
        }
    } else {
        switch (cmd) {
        case NV0073_CTRL_CMD_SYSTEM_GET_ACPI_ID_MAP: return sizeof(NV0073_CTRL_SYSTEM_GET_ACPI_ID_MAP_PARAMS);
        case NV0073_CTRL_CMD_SYSTEM_QUERY_DISPLAY_IDS_WITH_MUX: return sizeof(NV0073_CTRL_CMD_SYSTEM_QUERY_DISPLAY_IDS_WITH_MUX_PARAMS);
        }
    }
    return 0;
}
static int escape(int fd, unsigned nr, void *data, size_t size)
{
    if (ioctl(fd,_IOC(_IOC_READ|_IOC_WRITE,NV_IOCTL_MAGIC,nr,size),data)<0) {
        fprintf(stderr,"ioctl 0x%x failed: %s\n",nr,strerror(errno));return 0;
    }
    return 1;
}
static NvU32 control(int fd,NvU32 root,NvU32 object,int display,NvU32 cmd,void *data,size_t size)
{
    NVOS54_PARAMETERS p={0};
    if (read_size(cmd,display)==0 || read_size(cmd,display)!=size) return NV_ERR_INVALID_ARGUMENT;
    p.hClient=root;p.hObject=object;p.cmd=cmd;p.params=NV_PTR_TO_NvP64(data);p.paramsSize=(NvU32)size;
    if (!escape(fd,NV_ESC_RM_CONTROL,&p,sizeof(p))) return NV_ERR_GENERIC;
    printf("query 0x%08x status 0x%08x\n",cmd,p.status);fflush(stdout);return p.status;
}
static int alloc(int fd,NvU32 root,NvU32 parent,NvU32 requested,NvU32 class,void *data,size_t size,NvU32 *handle)
{
    NVOS64_PARAMETERS p={0};
    if (class!=NV01_ROOT && class!=NV01_DEVICE_0 && class!=NV04_DISPLAY_COMMON) return 0;
    p.hRoot=root;p.hObjectParent=parent;p.hObjectNew=requested;p.hClass=class;
    p.pAllocParms=NV_PTR_TO_NvP64(data);p.paramsSize=(NvU32)size;
    if (!escape(fd,NV_ESC_RM_ALLOC,&p,sizeof(p))) return 0;
    printf("allocate class 0x%x status 0x%08x\n",class,p.status);fflush(stdout);
    if (p.status!=NV_OK) return 0;
    *handle=p.hObjectNew;
    return *handle!=0;
}
static int same_release(void)
{
    char text[512];FILE *file=fopen("/proc/driver/nvidia/version","r");char *found;
    if (file==NULL) return 0;
    if (fgets(text,sizeof(text),file)==NULL) {fclose(file);return 0;}fclose(file);
    found=strstr(text,"620.70.06");
    return found!=NULL && found!=text && isspace((unsigned char)found[-1]) && isspace((unsigned char)found[9]);
}
static int self_test(void)
{
    const NvU32 denied[]={NV0073_CTRL_CMD_SYSTEM_EXECUTE_ACPI_METHOD,NV0073_CTRL_CMD_SPECIFIC_SET_ACPI_ID_MAPPING,NV0073_CTRL_CMD_DFP_SWITCH_DISP_MUX,NV0073_CTRL_CMD_DFP_RUN_PRE_DISP_MUX_OPERATIONS,NV0073_CTRL_CMD_DFP_RUN_POST_DISP_MUX_OPERATIONS,0,0xffffffffU};
    unsigned i;
    for (i=0;i<sizeof(denied)/sizeof(denied[0]);i++) if (read_size(denied[i],0)||read_size(denied[i],1)) return 1;
    if (read_size(NV0000_CTRL_CMD_GPU_GET_ATTACHED_IDS,1)||read_size(NV0073_CTRL_CMD_SYSTEM_GET_ACPI_ID_MAP,0)) return 1;
    if (!read_size(NV0000_CTRL_CMD_GPU_GET_ATTACHED_IDS,0)||!read_size(NV0000_CTRL_CMD_GPU_GET_ID_INFO_V2,0)||!read_size(NV0073_CTRL_CMD_SYSTEM_GET_ACPI_ID_MAP,1)||!read_size(NV0073_CTRL_CMD_SYSTEM_QUERY_DISPLAY_IDS_WITH_MUX,1)) return 1;
    puts("PASS: only four read-only queries accepted; ACPI execution, mapping setters and MUX actuators rejected");return 0;
}
int main(int argc,char **argv)
{
    int fd=-1,gpu_fd=-1,ok=0;NvU32 root=0,device=0,display=0,gpu=0;unsigned count=0,i;
    NV0000_CTRL_GPU_GET_ATTACHED_IDS_PARAMS ids;
    NV0000_CTRL_GPU_GET_ID_INFO_V2_PARAMS info={0};
    NV0080_ALLOC_PARAMETERS device_params={0};
    NV0073_CTRL_SYSTEM_GET_ACPI_ID_MAP_PARAMS map={0};
    NV0073_CTRL_CMD_SYSTEM_QUERY_DISPLAY_IDS_WITH_MUX_PARAMS mux={0};
    NvU32 map_result=NV_ERR_GENERIC,mux_result=NV_ERR_GENERIC;
    if (argc==2 && strcmp(argv[1],"--self-test")==0) return self_test();
    if (argc!=2 || strcmp(argv[1],"--read-only")!=0) {fprintf(stderr,"usage: %s --self-test | --read-only\n",argv[0]);return 2;}
    if (!same_release()) {fputs("refusing driver ABI mismatch (requires 620.70.06)\n",stderr);return 1;}
    fd=open("/dev/nvidiactl",O_RDWR|O_CLOEXEC);if(fd<0) {perror("nvidiactl");goto done;}
    if (!alloc(fd,0,0,0,NV01_ROOT,NULL,0,&root)) goto done;
    memset(&ids,0xff,sizeof(ids));
    if (control(fd,root,root,0,NV0000_CTRL_CMD_GPU_GET_ATTACHED_IDS,&ids,sizeof(ids))!=NV_OK) goto done;
    for(i=0;i<NV0000_CTRL_GPU_MAX_ATTACHED_GPUS;i++) if(ids.gpuIds[i]!=NV0000_CTRL_GPU_INVALID_ID) {gpu=ids.gpuIds[i];count++;}
    if (count!=1) {fprintf(stderr,"requires exactly one NVIDIA GPU; observed %u\n",count);goto done;}
    info.gpuId=gpu;
    if (control(fd,root,root,0,NV0000_CTRL_CMD_GPU_GET_ID_INFO_V2,&info,sizeof(info))!=NV_OK) goto done;
    printf("device_instance %u subdevice_instance %u\n",info.deviceInstance,info.subDeviceInstance);
    if (info.deviceInstance!=0 || info.subDeviceInstance!=0) {fputs("unsupported GPU instance; refusing assumptions\n",stderr);goto done;}
    gpu_fd=open("/dev/nvidia0",O_RDWR|O_CLOEXEC);if(gpu_fd<0) {perror("nvidia0");goto done;}
    {
        nv_ioctl_register_fd_t registration={.ctl_fd=fd};
        if(!escape(gpu_fd,NV_ESC_REGISTER_FD,&registration,sizeof(registration))) goto done;
    }
    device_params.deviceId=info.deviceInstance;
    if(!alloc(fd,root,root,0x80000001U,NV01_DEVICE_0,&device_params,sizeof(device_params),&device)) goto done;
    if(!alloc(fd,root,device,0x80000002U,NV04_DISPLAY_COMMON,NULL,0,&display)) goto done;
    {
        NvU32 status=control(fd,root,display,1,NV0073_CTRL_CMD_SYSTEM_GET_ACPI_ID_MAP,&map,sizeof(map));
        map_result=status;
        if(status==NV_OK) { for(i=0;i<NV0073_CTRL_SYSTEM_ACPI_ID_MAP_MAX_DISPLAYS;i++) if(map.acpiIdMap[i].displayId) printf("map display=0x%08x acpi=0x%08x flags=0x%08x\n",map.acpiIdMap[i].displayId,map.acpiIdMap[i].acpiId,map.acpiIdMap[i].flags); }
        else fprintf(stderr,"ACPI map observation unavailable\n");
        status=control(fd,root,display,1,NV0073_CTRL_CMD_SYSTEM_QUERY_DISPLAY_IDS_WITH_MUX,&mux,sizeof(mux));
        mux_result=status;
        if(status==NV_OK) printf("eligible_mux_display_mask=0x%08x\n",mux.muxDisplayMask);
    }
    ok=map_result==NV_OK && mux_result==NV_OK;
done:
    if(root && fd>=0) {
        NVOS00_PARAMETERS release={.hRoot=root,.hObjectParent=root,.hObjectOld=root};
        if(!escape(fd,NV_ESC_RM_FREE,&release,sizeof(release)) || release.status!=NV_OK) {fprintf(stderr,"client cleanup failed\n");ok=0;}
        else puts("query client released");
    }
    if(gpu_fd>=0) close(gpu_fd);
    if(fd>=0) close(fd);
    return ok?0:1;
}
