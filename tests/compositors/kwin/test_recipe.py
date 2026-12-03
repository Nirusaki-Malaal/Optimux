"""Version admission checks with explicit git-result doubles."""
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[3]/'components/compositors/kwin'
def load(name):
    spec=importlib.util.spec_from_file_location('kwin_'+name,ROOT/(name+'.py'))
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module
build=load('build');prepare=load('prepare')


class RecipeTests(unittest.TestCase):
    def test_supported_source_pairs_are_accepted(self):
        for head,tree in [('primary','primary-tree'),('compatible','compatible-tree')]:
            record={'base_commit':'primary','patched_tree':'primary-tree',
                    'compatible_bases':[dict(base_commit='compatible',patched_tree='compatible-tree')]}
            with patch.object(build.Path,'read_text',return_value=json.dumps(dict(sources=dict(kwin=record)))),patch.object(build.subprocess,'check_output',side_effect=[head,tree,'']),patch.object(build.subprocess,'run'):
                build.verify_source(Path('/fixture'))

    def test_crossed_tree_or_untracked_file_is_rejected(self):
        record={'base_commit':'primary','patched_tree':'primary-tree',
                'compatible_bases':[dict(base_commit='compatible',patched_tree='compatible-tree')]}
        for head,tree,untracked in [('primary','compatible-tree',''),('compatible','compatible-tree','unexpected.cpp')]:
            with patch.object(build.Path,'read_text',return_value=json.dumps(dict(sources=dict(kwin=record)))),patch.object(build.subprocess,'check_output',side_effect=[head,tree,untracked]),patch.object(build.subprocess,'run'):
                with self.assertRaises(ValueError):build.verify_source(Path('/fixture'))

    def test_unknown_tag_never_creates_a_checkout(self):
        with patch.object(prepare,'command') as command:
            with self.assertRaises(ValueError):prepare.prepare(Path('/fixture'),Path('/output'),'v0.0.0-unsupported')
            command.assert_not_called()


if __name__=='__main__':unittest.main()
