"""Explicit XRes boundary fixtures; actual game evidence is recorded separately."""
import copy
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch
from x11 import X11Resolver


class X11Tests(unittest.TestCase):
    def setUp(self):
        self.nodes={10:dict(start='1',exe='/usr/bin/xwayland-satellite'),20:dict(start='2',exe='/usr/lib/wine/wine')}
        self.windows=[dict(pid=10,title='Game',app_id='game.exe')]
        self.row=dict(pid=20,start='2',xid=100,classes=['game.exe','Game.exe'],title='Game')
        def info(pid):
            if pid not in self.nodes:raise ProcessLookupError(pid)
            return self.nodes[pid]
        self.resolver=X11Resolver(info)
    def resolve(self,rows):
        self.resolver.cache={(10,'1',':0'):(10,rows)}
        with patch.object(Path,'read_bytes',return_value=b'xwayland-satellite\0:0\0'),patch('x11.time.monotonic',return_value=10):
            return self.resolver.resolve(self.windows)
    def test_real_client_replaces_transport_without_mutating_input(self):
        old=copy.deepcopy(self.windows);r=self.resolve([self.row])[0]
        self.assertEqual(r['pid'],20);self.assertEqual(r['transport_pid'],10)
        self.assertEqual(r['pid_resolution'],'xres');self.assertEqual(self.windows,old)
    def test_pid_reuse_is_unknown(self):
        self.nodes[20]['start']='99'
        self.assertIsNone(self.resolve([self.row])[0]['pid'])
    def test_ambiguous_clients_are_unknown(self):
        self.nodes[30]=dict(start='3',exe='/usr/lib/wine/wine')
        self.assertIsNone(self.resolve([self.row,self.row|dict(pid=30,start='3',xid=200)])[0]['pid'])
    def test_same_process_multiple_windows_does_not_create_ambiguity(self):
        self.assertEqual(self.resolve([self.row,self.row|dict(xid=200)])[0]['pid'],20)
    def test_class_and_title_must_both_match(self):
        for change in (dict(title='Other'),dict(classes=['other.exe']),dict(xid=None)):
            self.assertIsNone(self.resolve([self.row|change])[0]['pid'])
    def test_probe_failure_never_falls_back_to_proxy_gpu(self):
        with patch.object(Path,'read_bytes',return_value=b'xwayland-satellite\0:0\0'),patch('x11.subprocess.run',side_effect=subprocess.TimeoutExpired('probe',2)):
            self.assertIsNone(self.resolver.resolve(self.windows)[0]['pid'])
    def test_missing_display_never_falls_back_to_proxy_gpu(self):
        with patch.object(Path,'read_bytes',return_value=b'xwayland-satellite\0'):
            self.assertIsNone(self.resolver.resolve(self.windows)[0]['pid'])
    def test_native_window_is_unchanged(self):
        self.nodes[10]['exe']='/usr/bin/firefox'
        self.assertEqual(self.resolver.resolve(self.windows),self.windows)


if __name__=='__main__':unittest.main()
