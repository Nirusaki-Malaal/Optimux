"""The default bootstrap must not select a stale release on an installed system."""
import contextlib
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'installer'))
import cli

class DefaultSourceTests(unittest.TestCase):
    def check(self,args):
        with patch.object(cli.backend,'plan',return_value={}) as plan,contextlib.redirect_stdout(io.StringIO()) as out:
            cli.main(args)
        return plan.call_args.kwargs,json.loads(out.getvalue())

    def test_default_check_uses_checkout_even_with_existing_runtime(self):
        with patch.object(cli.backend,'inspect',return_value={'runtime':'/existing','compositor':{'id':'niri'}}):
            call,result=self.check(['--check'])
        self.assertTrue(call['source'])
        self.assertEqual(result['install_source'],'checkout')

    def test_default_install_plan_uses_checkout(self):
        call,result=self.check(['--plan','--install','all'])
        self.assertTrue(call['source'])
        self.assertEqual(result['install_source'],'checkout')

    def test_explicit_release_still_selects_catalog(self):
        call,result=self.check(['--release','--check'])
        self.assertFalse(call['source'])
        self.assertEqual(result['install_source'],cli.backend.catalog()['tag'])
