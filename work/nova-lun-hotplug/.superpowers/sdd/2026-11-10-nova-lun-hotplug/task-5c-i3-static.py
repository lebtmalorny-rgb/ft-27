from pathlib import Path
import subprocess, sys
print('PYTHON', sys.version)
paths = sorted(set(subprocess.check_output(['git', 'diff', '--name-only', '25c30c067d357f47ed960b403d3efc7199de81d8'], text=True).splitlines() + subprocess.check_output(['git', 'ls-files', '--others', '--exclude-standard'], text=True).splitlines()))
for path in paths:
    if path.endswith('.py'):
        compile(Path(path).read_bytes(), path, 'exec')
        print('COMPILE OK', path)
for base in ('25c30c067d357f47ed960b403d3efc7199de81d8', 'db5289075e6009fe8449e74a6999f0adadfc8c1e'):
    command = ['git', 'diff', '--check', base]
    print('COMMAND', ' '.join(command), flush=True)
    result = subprocess.run(command)
    print('EXIT', result.returncode, flush=True)
    result.check_returncode()
