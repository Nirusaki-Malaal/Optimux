import contextlib
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'components/policy'))
import terminal
from terminal_views import rows, plain


class ViewTests(unittest.TestCase):
    def test_compatibility_report_is_readable_without_a_compositor(self):
        data = dict(identity=dict(product='Predator PHN16-71',bios='V1.18'),
                    cpu='i7-13700HX',method_code_matches=dict(MXDS=True),
                    kwin=dict(state='unavailable'),blockers=['Sleep/wake unverified'])
        with patch.dict(terminal.os.environ, {'OPTIMUS_CONTROL_ROOT':'/fixture'}), patch.object(terminal.sys.stdin,'isatty',return_value=False), patch.object(terminal.Backend,'connect',side_effect=AssertionError('Must not discover a session')), patch.object(terminal.Backend,'compatibility',return_value=data), contextlib.redirect_stdout(io.StringIO()) as output:
            terminal.main(['compatibility'])
        text = output.getvalue()
        self.assertIn('i7-13700HX',text)
        self.assertIn('Sleep/wake unverified',text)
        self.assertNotIn('method_code_matches',text)

    def test_power_labels_replace_raw_keys_and_hide_build_ids(self):
        value = dict(devices=[dict(runtime_status='suspended', power_state='D3cold', active_ms='60000', suspended_ms='120000', d3cold_allowed='1', control='auto', pci='0000:05:00.0')], reboot_required=False, fine_grained_explicitly_selected=True, loaded_nvidia_build_id='secret-hash')
        text = plain('power', value)
        self.assertIn('Sleeping', text)
        self.assertIn('D3cold', text)
        self.assertIn('2m 0s', text)
        self.assertNotIn('runtime_status', text)
        self.assertNotIn('secret-hash', text)
        self.assertIn('secret-hash', '\n'.join(t for _, t in rows('power', value, 70, True)))

    def test_logs_have_real_lines_wrap_and_select_one_file(self):
        data = {'/tmp/first.log': 'first line\n\x1b[31merror: '+('long text '*20), '/tmp/second.log': 'other file'}
        result = rows('logs', data, 40)
        self.assertTrue(any(style == 'error' for style, _ in result))
        self.assertTrue(all(len(text) <= 40 for _, text in result))
        self.assertNotIn('other file', '\n'.join(text for _, text in result))
        self.assertNotIn('\\n', plain('logs', data))
        self.assertNotIn('\x1b', plain('logs', data))
        self.assertIn('other file', '\n'.join(text for _, text in rows('logs', data, 60, selection=1)))

    def test_update_failures_and_rules_are_readable(self):
        text = plain('updates', {'queue': {'targets': ['niri']}, 'build': {'state': 'failed', 'candidates': [{'recipe': 'driver', 'error': 'compiler failed'}]}})
        self.assertIn('compiler failed', text)
        self.assertIn('niri', text)
        text = plain('rules', {'rules': [{'app_id': 'steam_app_*', 'enabled': True}], 'mode': 'auto', 'execution_enabled': False})
        self.assertIn('steam_app_*   [Enabled]', text)
        self.assertIn('Observe only', text)

    def test_json_is_opt_in_and_non_tty_default_is_readable(self):
        for args, machine in [(['power'], False), (['power', '--json'], True), (['--json', 'power'], True)]:
            with self.subTest(args=args), patch.dict(terminal.os.environ, {'OPTIMUS_CONTROL_ROOT': '/fixture'}), patch.object(terminal.sys.stdin, 'isatty', return_value=False), patch.object(terminal, 'power_status', return_value={'devices': []}), contextlib.redirect_stdout(io.StringIO()) as output:
                terminal.main(args)
            text = output.getvalue()
            self.assertEqual(text.startswith('{'), machine)

    def test_direct_read_commands_enter_the_requested_tui_page(self):
        for command in ('status', 'power', 'logs', 'updates', 'rules', 'compatibility'):
            with self.subTest(command=command), patch.dict(terminal.os.environ, {'OPTIMUS_CONTROL_ROOT': '/fixture'}), patch.object(terminal.sys.stdin, 'isatty', return_value=True), patch.object(terminal.sys.stdout, 'isatty', return_value=True), patch.object(terminal.curses, 'wrapper') as wrapper, patch.object(terminal, 'dashboard') as dashboard:
                terminal.main([command])
                wrapper.call_args.args[0](object())
                self.assertEqual(dashboard.call_args.args[2], command)
