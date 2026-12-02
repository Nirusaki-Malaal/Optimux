// SPDX-License-Identifier: MIT
// nv_get_pci_sysfs_config: Copyright (c) 2019-2026 NVIDIA CORPORATION & AFFILIATES.
#include <linux/module.h>
#ifdef OPTIMUX_RTD3_INIT_FS
#include <linux/fs_struct.h>
#endif
#include <linux/kthread.h>
#include <linux/completion.h>
#include <linux/pci.h>
#include <linux/fs.h>
#include <linux/seq_file.h>
#include <linux/kernfs.h>
#define NV_FILESYSTEM_ACCESS_AVAILABLE 1
#define NV_SEQ_READ_ITER_PRESENT
#define NV_PCI_DOMAIN_NUMBER(d) pci_domain_nr((d)->bus)
#define NV_PCI_BUS_NUMBER(d) ((d)->bus->number)
#define NV_PCI_SLOT_NUMBER(d) PCI_SLOT((d)->devfn)
typedef struct { struct file *sysfs_config_file; } nv_linux_state_t;
static void nv_get_pci_sysfs_config
(
    struct pci_dev *pci_dev,
    nv_linux_state_t *nvl
)
{
#if NV_FILESYSTEM_ACCESS_AVAILABLE
    char filename[50];
    int ret;

    ret = snprintf(filename, sizeof(filename),
                   "/sys/bus/pci/devices/%04x:%02x:%02x.0/config",
                   NV_PCI_DOMAIN_NUMBER(pci_dev),
                   NV_PCI_BUS_NUMBER(pci_dev),
                   NV_PCI_SLOT_NUMBER(pci_dev));
    if (ret > 0 && ret < sizeof(filename))
    {
        struct file *file;
#ifdef OPTIMUX_RTD3_INIT_FS
        scoped_with_init_fs()
            file = filp_open(filename, O_RDONLY, 0);
#else
        file = filp_open(filename, O_RDONLY, 0);
#endif
        if (!IS_ERR(file))
        {
#if defined(NV_SEQ_READ_ITER_PRESENT)
            /*
             * Sanity check for confirming if file path is mounted over
             * sysfs file system.
             */
            if ((file->f_inode != NULL) && (file->f_inode->i_sb != NULL) &&
                (strcmp(file->f_inode->i_sb->s_id, "sysfs") == 0))
            {
                struct seq_file *sf = file->private_data;

                /*
                 * Sanity check for confirming if 'file->private_data'
                 * actually points to 'struct seq_file'.
                 */
                if ((sf != NULL) && (sf->file == file) && (sf->op == NULL))
                {
                    struct kernfs_open_file *of = sf->private;

                    /*
                     * Sanity check for confirming if 'sf->private'
                     * actually points to 'struct kernfs_open_file'.
                     */
                    if ((of != NULL) && (of->file == file) &&
                        (of->seq_file == sf))
                    {
                        nvl->sysfs_config_file = file;
                    }
                }
            }

            if (nvl->sysfs_config_file == NULL)
            {
                filp_close(file, NULL);
            }
#else
            nvl->sysfs_config_file = file;
#endif
        }
    }
#endif
}


static int probe_check(void *unused)
{
 struct pci_dev *dev=pci_get_domain_bus_and_slot(0,1,0);
 nv_linux_state_t state={0};
 struct file *f;
 if (!dev) return -ENODEV;
 nv_get_pci_sysfs_config(dev,&state);
 pr_info("optimux_rtd3_probe: upstream_check=%s\n",state.sysfs_config_file?"PASS":"FAIL");
 if(state.sysfs_config_file) filp_close(state.sysfs_config_file,NULL);
 f=filp_open("/sys/bus/pci/devices/0000:01:00.0/config",O_RDONLY,0);
 if(IS_ERR(f)) pr_info("optimux_rtd3_probe: unscoped_open_error=%ld\n",PTR_ERR(f));
 else {
  struct seq_file *sf=f->private_data;
  pr_info("optimux_rtd3_probe: super_id=%s private_present=%d\n",f->f_inode->i_sb->s_id,sf!=NULL);
  if(sf) {
   pr_info("optimux_rtd3_probe: sf_file_matches=%d sf_op_null=%d sf_private_present=%d\n",sf->file==f,sf->op==NULL,sf->private!=NULL);
   if(sf->file==f && sf->private) {
    struct kernfs_open_file *of=sf->private;
    pr_info("optimux_rtd3_probe: of_file_matches=%d of_seq_matches=%d\n",of->file==f,of->seq_file==sf);
   }
  }
  filp_close(f,NULL);
 }
 pci_dev_put(dev);
 return 0;
}
static DECLARE_COMPLETION(worker_done);
static int probe_worker(void *unused)
{
 probe_check(NULL);
 complete(&worker_done);
 return 0;
}
static int __init probe_init(void)
{
 struct task_struct *thread;
 pr_info("optimux_rtd3_probe: caller context\n");
 probe_check(NULL);
 pr_info("optimux_rtd3_probe: kthread context\n");
 thread=kthread_run(probe_worker,NULL,"optimux-rtd3-read");
 if(IS_ERR(thread)) return PTR_ERR(thread);
 wait_for_completion(&worker_done);
 return 0;
}
static void __exit probe_exit(void) {}
module_init(probe_init);
module_exit(probe_exit);
MODULE_LICENSE("Dual MIT/GPL");
