import importlib
import json
import re
from runtime import ROOT


def module_for(kind,name,fallback):
    directory=ROOT/'manifests'/kind
    entries=fallback
    if directory.is_dir():
        entries={}
        for path in directory.glob('*.json'):
            item=json.loads(path.read_text())
            if item.get('api_version')!=1 or not re.fullmatch(kind+r'\.[a-z][a-z0-9_]*',item.get('module','')):
                raise RuntimeError('Invalid '+kind+' manifest')
            if item['id'] in entries:raise RuntimeError('Duplicate '+kind+' component')
            entries[item['id']]=item['module']
    if name not in entries:raise RuntimeError('Unsupported '+kind+' component: '+name)
    module=importlib.import_module(entries[name])
    if module.API_VERSION!=1:raise RuntimeError('Incompatible '+kind+' API')
    return module
