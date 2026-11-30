import ast
from collections import Counter
import difflib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

root = Path('.superpowers/sdd/2026-11-10-nova-lun-hotplug')
base = '4302e7a7ed7472605ede0d3691e01fa6c0ae3fc1'
files = [p for p in subprocess.check_output(
    ['git', 'diff', '--name-only', base], text=True).splitlines()
    if p.endswith('.py')]
command = [sys.executable, '-m', 'flake8', '--isolated', '--select=E,F,W',
    '--ignore=E121,E122,E123,E124,E125,E126,E127,E128,E129,E131,E251,W504,E731'] + files
print('PYTHONDONTWRITEBYTECODE=1')
print('PYTHONPATH=' + os.environ['PYTHONPATH'])
print('COMMAND', ' '.join(command), flush=True)
style = subprocess.run(command, capture_output=True, text=True)
print(style.stdout, end='')
print(style.stderr, end='')
print('RAW STYLE EXIT', style.returncode)
findings = style.stdout.splitlines()
assert len(findings) == 6, findings
name = 'nova/privsep/fs.py'
old = subprocess.check_output(['git', 'show', base + ':' + name], text=True)
current = Path(name).read_text()
line_map = {}
for block in difflib.SequenceMatcher(None, old.splitlines(), current.splitlines(), autojunk=False).get_matching_blocks():
    for offset in range(block.size):
        line_map[block.b + offset + 1] = block.a + offset + 1
for finding in findings:
    match = re.fullmatch(r'nova/privsep/fs.py:(\d+):5: F824 `global (_MKFS_COMMAND|_DEFAULT_MKFS_COMMAND)` is unused: name is never assigned in scope', finding)
    assert match, finding
    assert int(match[1]) in line_map, finding
print('STYLE CLASSIFICATION: 0 introduced, 6 exact unchanged baseline F824')

expected = json.loads((root / 'task-5a2p-fix-format-ast.json').read_text())
normalizations = {
    'test_nonterminal_and_untagged_events_have_inspectable_no_effect_outcome':
    'test_nonterminal_untagged_events_have_no_effect_outcome',
    'test_direct_extension_without_action_enqueues_then_executes_original_event':
    'test_direct_extension_creates_action_then_executes_original_event',
    'test_direct_extension_under_active_lun_is_durable_without_action_or_native_work':
    'test_direct_extension_under_active_lun_defers_action_and_native',
    'Task5b must call this from durable DISPATCHED/UNKNOWN lifecycle evidence':
    'Task5b calls this from durable DISPATCHED/UNKNOWN lifecycle evidence',
}
for path, before in expected.items():
    for old, new in normalizations.items():
        before = before.replace(old, new)
    source = Path(path).read_text()
    assert before == ast.dump(ast.parse(source), include_attributes=False), path
    compile(source, path, 'exec')
print('AST/COMPILE: 35/35; only explicit three test names and one docstring normalization')
subprocess.run(['git', 'diff', '--check'], check=True)
print('GIT DIFF --CHECK: clean')
warnings = Counter()
for line in (root / 'task-5a2p-fix-final-tests.log').read_text().splitlines():
    match = re.search(r'(?:DeprecationWarning|SADeprecationWarning): (.*)', line)
    if match:
        warnings[match[1]] += 1
print('DEPENDENCY/MIGRATION WARNING COUNTS', json.dumps(warnings, sort_keys=True))
print('VERIFICATION EXIT 0')
