"""Run the selected local suites against reconstructed project sources."""
import argparse
import json
import os
from pathlib import Path
import subprocess

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('sources', type=Path)
parser.add_argument('suite', choices=('core', 'lifecycle', 'companion', 'client'))
parser.add_argument('--python', required=True, type=Path,
                    help='Python with the required Nova test dependencies')
args = parser.parse_args()
sources = args.sources.resolve()
env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', OS_TEST_TIMEOUT='45',
           PYTHONPATH=str(sources / 'os-brick'), PBR_VERSION='0.0.0.dev2193')
env.pop('NOVA_UNIT_SYNC_TPOOL', None)
if args.suite == 'client':
    env['PYTHONPATH'] = str(sources / 'nova/tools/lun-hotplug-client')
    command = [str(args.python.absolute()), '-m', 'unittest', 'discover',
               '-s', 'tools/lun-hotplug-client/tests', '-v']
else:
    selections = json.loads((Path(__file__).parent / 'selections.json').read_text())
    command = [str(args.python.absolute()), str(sources / 'nova/validation/run-unit.py'),
               *selections[args.suite]]
    if args.suite == 'lifecycle':
        env['NOVA_UNIT_SYNC_TPOOL'] = '1'
raise SystemExit(subprocess.call(command, cwd=sources / 'nova', env=env))
