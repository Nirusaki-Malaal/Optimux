"""KWin observation fixtures; these do not simulate a hardware handoff."""
import json
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from adapters import kwin
from engine import Engine
from session_backend import session_backend


class KWinObservationTests(unittest.TestCase):
    def test_typed_dbus_identity_replies_are_decoded(self):
        self.assertEqual(kwin.decode_reply('(uint32 1000,)\n'),1000)
        self.assertEqual(kwin.decode_reply("(':1.504',)"),':1.504')
        with self.assertRaises(ValueError):kwin.decode_reply("(__import__('os'),)")

    def state(self):
        return dict(api_version=1,backend='kwin',route='intel',phase='unbound',
                    native=True,session_active=True,busy=False,available_targets=['nvidia'],error='')

    def test_display_metrics_are_read_but_switching_is_not_advertised(self):
        screen=dict(outputs=[dict(name='eDP-1',type=7,enabled=True,connected=True,
            scale=1.25,currentModeId='1',modes=[dict(id='1',refreshRate=165.0,size=dict(width=1920,height=1200))])])
        with patch.object(kwin,'query',return_value=self.state()),patch('adapters.kwin_manual.busy',return_value=False),patch.object(kwin.subprocess,'run',return_value=SimpleNamespace(stdout=json.dumps(screen))):
            status=kwin.display_status()
        self.assertEqual((status['refresh'],status['scale'],status['resolution']),('165 Hz','125%','1920 × 1200'))
        self.assertTrue(status['available'])
        self.assertIsNone(status['error'])
        self.assertEqual(status['available_targets'],[])
        self.assertIn('updated KWin',status['limitation'])

    def test_new_manual_api_advertises_only_the_other_gpu(self):
        state=self.state();state.update(manual_api=2,experimental_enabled=True,controller_ready=True)
        screen=dict(outputs=[dict(name='eDP-1',type=7,enabled=True,connected=True,
            scale=1.25,currentModeId='1',modes=[dict(id='1',refreshRate=165.0,size=dict(width=1920,height=1200))])])
        with patch.object(kwin,'query',return_value=state),patch('adapters.kwin_manual.busy',return_value=False),patch.object(kwin.subprocess,'run',return_value=SimpleNamespace(stdout=json.dumps(screen))):
            self.assertEqual(kwin.display_status()['available_targets'],['nvidia'])
        with patch.object(kwin,'query',return_value=state),patch('adapters.kwin_manual.busy',return_value=True),patch.object(kwin.subprocess,'run',return_value=SimpleNamespace(stdout=json.dumps(screen))):
            self.assertEqual(kwin.display_status()['available_targets'],[])

    def test_observation_always_inhibits_automatic_execution(self):
        with patch.object(kwin,'query',return_value=self.state()),patch.object(kwin,'pid',return_value=123):
            sample=kwin.Observer(None).collect([])
        decision=Engine().decide(sample,'auto',0)
        self.assertEqual(decision['state'],'inhibited')
        self.assertIsNone(decision['recommendation'])
        self.assertTrue(sample['unknown_workload'])
        self.assertFalse(kwin.executor.desktop_ready('nvidia',[]))
        with patch.object(kwin,'bus') as bus:
            with self.assertRaises(RuntimeError):kwin.executor.execute('nvidia',[],{},'/fixture')
            bus.assert_not_called()

    def test_wrong_protocol_is_not_a_working_connection(self):
        with patch.object(kwin,'bus',return_value=json.dumps(dict(api_version=99,backend='kwin'))):
            with self.assertRaises(RuntimeError):kwin.query()

    def test_kde_session_overrides_saved_niri_default(self):
        with patch.dict('os.environ',{'XDG_CURRENT_DESKTOP':'KDE'},clear=True):
            self.assertEqual(session_backend('niri'),'kwin')
        with patch.dict('os.environ',{'XDG_CURRENT_DESKTOP':'niri'},clear=True):
            self.assertEqual(session_backend('kwin'),'niri')
        with patch.dict('os.environ',{'XDG_CURRENT_DESKTOP':'KDE','OPTIMUS_BACKEND':'niri'},clear=True):
            self.assertEqual(session_backend('kwin'),'niri')


if __name__=='__main__':unittest.main()
