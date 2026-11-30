import ast
import autopep8
from pathlib import Path
import re
import subprocess

for name in subprocess.check_output(['git','diff','--name-only'],text=True).splitlines():
    if not name.endswith('.py'): continue
    path=Path(name)
    source=path.read_text()
    before=ast.dump(ast.parse(source))
    diff=subprocess.check_output(['git','diff','-U0','--',name],text=True)
    ranges=[]
    for match in re.finditer(r'^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@', diff, re.M):
        first,count=int(match[1]),int(match[2] or 1)
        if count: ranges.append((first,first+count-1))
    for start,end in reversed(ranges):
        source=autopep8.fix_code(source, options={'select':['E1'], 'line_range':[start,end]})
    assert ast.dump(ast.parse(source)) == before,name
    path.write_text(source)
    print('Changed-lines indentation AST identical',name)
