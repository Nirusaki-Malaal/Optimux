import os
from plugins import module_for

PROFILES={'intel-nvidia':'sensors.intel_nvidia'}


def create_workloads(process_info):
    name=os.environ.get('OPTIMUS_TELEMETRY_PROFILE','intel-nvidia')
    return module_for('sensors',name,PROFILES).create(process_info)
