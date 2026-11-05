import io
import json
import os
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import installer
import updates
import platform_boot


def bundle(root,version='test-1',payload=b'first',member='bin/app',kind='file'):
    root.mkdir();archive=root/'core.tar.gz'
    with tarfile.open(archive,'w:gz') as t:
        entry=tarfile.TarInfo(member);entry.mode=0o755
        if kind=='link':entry.type=tarfile.SYMTYPE;entry.linkname='/tmp/outside'
        else:entry.size=len(payload)
        t.addfile(entry,io.BytesIO(payload) if kind=='file' else None)
    import hashlib
    m=dict(schema=1,version=version,arch='x86_64',platform=dict(product='fixture',bios='fixture'),compositors={},components={
        'core':dict(archive='core.tar.gz',sha256=installer.sha(archive),requires=[],files={member:dict(sha256=hashlib.sha256(payload).hexdigest(),size=len(payload),mode=0o755)})})
    (root/'manifest.json').write_text(json.dumps(m));return m


class InstallTests(unittest.TestCase):
    def test_versioned_install_and_rollback(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d);a=d/'a';b=d/'b';prefix=d/'prefix with spaces'
            bundle(a);bundle(b,'test-2',b'second')
            installer.install(a,prefix,['core'],'/runtime','none',check_host=False)
            installer.install(b,prefix,['core'],'/runtime','none',check_host=False)
            self.assertEqual((prefix/'current/bin/app').read_bytes(),b'second')
            installer.activate(prefix,'test-1')
            self.assertEqual((prefix/'current/bin/app').read_bytes(),b'first')
            self.assertEqual((prefix/'current').stat().st_mode&0o777,0o755)
    def test_bad_archive_keeps_active_release(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d);a=d/'a';b=d/'b';prefix=d/'prefix';bundle(a);bundle(b,'test-2')
            installer.install(a,prefix,['core'],'/runtime','none',check_host=False)
            (b/'core.tar.gz').write_bytes(b'corrupt')
            with self.assertRaises(ValueError):installer.install(b,prefix,['core'],'/runtime','none',check_host=False)
            self.assertEqual(os.readlink(prefix/'current'),'releases/test-1')
            self.assertFalse((prefix/'releases/test-2').exists())
    def test_tampered_release_cannot_activate(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d);a=d/'a';prefix=d/'prefix';bundle(a)
            installer.install(a,prefix,['core'],'/runtime','none',check_host=False)
            (prefix/'current/bin/app').write_bytes(b'changed')
            with self.assertRaises(ValueError):installer.activate(prefix,'test-1')
    def test_unsafe_archive_names_and_symlinks_are_rejected(self):
        for member,kind in (('../escape','file'),('/absolute','file'),('bin/app','link')):
            with self.subTest(member=member),tempfile.TemporaryDirectory() as d:
                d=Path(d);a=d/'a';bundle(a,member=member,kind=kind)
                with self.assertRaises(ValueError):installer.install(a,d/'prefix',['core'],'/runtime','none',check_host=False)
                self.assertFalse((d/'escape').exists())
    def test_unknown_dependency_and_cycle_are_rejected(self):
        m={'components':{'a':dict(files={},requires=['b']),'b':dict(files={},requires=['a'])}}
        with self.assertRaises(ValueError):installer.selection(m,['a'])
        with self.assertRaises(ValueError):installer.selection(m,['unknown'])
    def test_components_cannot_overwrite_each_other(self):
        m={'components':{'a':dict(files={'same':{}},requires=[]),'b':dict(files={'same':{}},requires=[])}}
        with self.assertRaises(ValueError):installer.selection(m,['a','b'])


class UpdateTests(unittest.TestCase):
    def test_queue_merges_targets_without_running_a_build(self):
        with tempfile.TemporaryDirectory() as d:
            q=Path(d)/'queue'
            with patch.object(updates.subprocess,'run') as run:
                updates.enqueue(q,['niri'],{'niri':'1'});updates.enqueue(q,['linux'],{'niri':'2'})
            run.assert_not_called()
            self.assertEqual(json.loads((q/'request.json').read_text())['targets'],['linux','niri'])
    def test_exact_recipe_stages_once_and_never_activates(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d);q=d/'queue';state=d/'state';c=d/'recipes.json'
            updates.enqueue(q,['niri'],{'niri':'1'})
            import sys
            c.write_text(json.dumps(dict(schema=1,recipes=[dict(id='fixture',match={'niri':'1'},commands=[[sys.executable,'-c',"from pathlib import Path; Path('built').write_text('fixture')"]])])))
            r=updates.worker(q,state,c,allow_root=True,versions_fn=lambda:{'niri':'1'})
            self.assertEqual(r['state'],'staged');self.assertFalse(r['active_release_changed'])
            self.assertEqual(updates.worker(q,state,c,allow_root=True,versions_fn=lambda:{'niri':'1'}),r)
    def test_failed_build_and_unsupported_version_do_not_activate(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d);q=d/'queue';state=d/'state';c=d/'recipes.json'
            updates.enqueue(q,['niri'],{'niri':'1'})
            c.write_text(json.dumps(dict(schema=1,recipes=[])))
            self.assertEqual(updates.worker(q,state,c,allow_root=True,versions_fn=lambda:{'niri':'1'})['state'],'unsupported')
            updates.enqueue(q,['niri'],{'niri':'1'})
            c.write_text(json.dumps(dict(schema=1,recipes=[dict(id='fixture',match={'niri':'1'},commands=[['/does-not-exist']])])))
            r=updates.worker(q,state,c,allow_root=True,versions_fn=lambda:{'niri':'1'})
            self.assertEqual(r['state'],'failed');self.assertFalse(r['active_release_changed'])
    def test_changed_package_versions_supersede_a_build(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d);q=d/'queue';c=d/'recipes.json';updates.enqueue(q,['niri'],{'niri':'1'})
            c.write_text(json.dumps(dict(schema=1,recipes=[dict(id='fixture',match={'niri':'1'},commands=[])])))
            versions=iter([{'niri':'1'},{'niri':'2'}])
            self.assertEqual(updates.worker(q,d/'state',c,allow_root=True,versions_fn=lambda:next(versions))['state'],'superseded')


class BootTests(unittest.TestCase):
    def test_separate_boot_filesystem_and_preserved_root_arguments(self):
        mount=dict(target='/boot',fsroot='/',uuid='fixture-uuid')
        value=platform_boot.grub_entry('fixture-kernel','BOOT_IMAGE=/old root=UUID=root-id rw rootflags=subvol=@ quiet nvidia_drm.fbdev=1',mount,True)
        self.assertIn('/optimus-control/fixture-kernel/vmlinuz',value)
        self.assertIn('root=UUID=root-id',value);self.assertIn('rootflags=subvol=@',value)
        self.assertIn('nvidia_drm.fbdev=0',value);self.assertNotIn('fbdev=1',value)
        self.assertIn('/intel-ucode.img',value);self.assertNotIn('BOOT_IMAGE=',value)
    def test_btrfs_boot_path_contains_filesystem_root(self):
        mount=dict(target='/',fsroot='/@',uuid='fixture-uuid')
        self.assertEqual(platform_boot.grub_path('/boot/optimus-control/k/vmlinuz',mount),'/@/boot/optimus-control/k/vmlinuz')
    def test_boot_staging_keeps_stock_entry_and_records_backup(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d);b=d/'bundle';prefix=d/'prefix';root=d/'sysroot';bundle(b)
            installer.install(b,prefix,['core'],'/runtime','none',check_host=False)
            release=(prefix/'current').resolve();receipt=json.loads((release/'receipt.json').read_text())
            receipt['components'].append('platform-acer-phn16')
            additions={'kernel/vmlinuz':b'kernel fixture','kernel/initramfs.img':b'initramfs fixture',
                'kernel/modules/fixture-kernel/kernel/fixture.ko':b'module fixture',
                'manifests/profiles/acer-phn16-71-v120.json':json.dumps(dict(kernel='fixture-kernel',product='fixture',bios='fixture')).encode()}
            for name,data in additions.items():
                p=release/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data);p.chmod(0o644)
                receipt['files'][name]=dict(sha256=installer.sha(p),mode=0o644,size=len(data))
            (release/'receipt.json').write_text(json.dumps(receipt))
            stock=root/'boot/grub/grub.cfg';stock.parent.mkdir(parents=True);stock.write_text('stock fixture')
            report=platform_boot.prepare(prefix,root,True,mount=dict(target='/',fsroot='/',uuid='fixture'),cmdline='root=UUID=root rw')
            self.assertTrue(report['applied']);self.assertEqual(stock.read_text(),'stock fixture')
            self.assertTrue((root/'etc/grub.d/45_optimus_control').exists())
            self.assertEqual((root/'boot/optimus-control/fixture-kernel/vmlinuz').read_bytes(),b'kernel fixture')
            self.assertTrue((prefix/'boot-backup/rollback.json').exists())


if __name__=='__main__':unittest.main()
