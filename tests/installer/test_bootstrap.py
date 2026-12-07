"""Exercise the real shell bootstrap with a local GitHub API double."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class BootstrapTests(unittest.TestCase):
    def test_headless_bootstrap_uses_one_pinned_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            temporary = Path(directory)
            gh = temporary / 'gh'
            gh.write_text('#!' + sys.executable + '\n' + '''
import json, os, pathlib, sys
if sys.argv[1:3] == ['auth', 'status']:
    raise SystemExit(0)
endpoint = sys.argv[-1]
with open(os.environ['API_CALL_LOG'], 'a') as log:
    log.write(endpoint + '\\n')
if '/commits/' in endpoint:
    print(json.dumps({'sha': 'a' * 40}))
else:
    relative = endpoint.split('/contents/', 1)[1].split('?', 1)[0]
    sys.stdout.buffer.write((pathlib.Path(os.environ['FIXTURE_ROOT']) / relative).read_bytes())
''')
            gh.chmod(0o755)
            log = temporary / 'calls'
            environment = dict(os.environ, PATH=str(temporary) + os.pathsep + os.environ['PATH'],
                               API_CALL_LOG=str(log), FIXTURE_ROOT=str(ROOT))
            result = subprocess.run(['sh', str(ROOT / 'install.sh')], env=environment,
                                    capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout.split('\n', 1)[1])
            self.assertFalse(report['changes_running_session'])
            calls = log.read_text().splitlines()
            self.assertEqual(len(calls), 6)
            self.assertTrue(all('?ref=' + 'a' * 40 in call for call in calls[1:]))
            self.assertFalse(any('tarball' in call for call in calls))

    def test_source_bootstrap_downloads_the_pinned_checkout(self):
        with tempfile.TemporaryDirectory() as directory:
            temporary=Path(directory)
            gh=temporary/'gh'
            gh.write_text('#!'+sys.executable+'\n'+"""
import io,json,os,pathlib,sys,tarfile
if sys.argv[1:3]==['auth','status']:raise SystemExit(0)
endpoint=sys.argv[-1]
with open(os.environ['API_CALL_LOG'],'a') as log:log.write(endpoint+'\\n')
if '/commits/' in endpoint:print(json.dumps({'sha':'b'*40}))
else:
    assert endpoint.endswith('/tarball/'+'b'*40)
    data=io.BytesIO()
    with tarfile.open(fileobj=data,mode='w:gz') as tar:
        for name in ('cli.py','backend.py','catalog.json','source.py'):
            tar.add(pathlib.Path(os.environ['FIXTURE_ROOT'])/'installer'/name,arcname='snapshot/installer/'+name)
    sys.stdout.buffer.write(data.getvalue())
""")
            gh.chmod(0o755)
            log=temporary/'calls'
            environment=dict(os.environ,PATH=str(temporary)+os.pathsep+os.environ['PATH'],
                API_CALL_LOG=str(log),FIXTURE_ROOT=str(ROOT))
            result=subprocess.run(['sh',str(ROOT/'install.sh'),'--source','--check'],env=environment,
                capture_output=True,text=True,timeout=20)
            self.assertEqual(result.returncode,0,result.stderr)
            report=json.loads(result.stdout[result.stdout.index('{'):])
            self.assertEqual(report['install_source'],'checkout')
            calls=log.read_text().splitlines()
            self.assertEqual(len(calls),2)
            self.assertTrue(calls[1].endswith('/tarball/'+'b'*40))


if __name__ == '__main__':
    unittest.main()
