import ast
import io
import pathlib
import re
import subprocess
import tokenize
import textwrap

paths=set(subprocess.check_output(['git','diff','--name-only'],text=True).splitlines())
paths.update(subprocess.check_output(['git','ls-files','--others','--exclude-standard'],text=True).splitlines())
log=pathlib.Path('.superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5d-i2-i3-style-first.log').read_text()
unused={}
for line in log.splitlines():
    match=re.match(r'([^:]+):(\d+):\d+: F401 ',line)
    if match:
        unused.setdefault(match[1],set()).add(int(match[2]))
for name in sorted(paths):
    if not name.endswith('.py'):
        continue
    p=pathlib.Path(name)
    original=p.read_text()
    lines=original.splitlines()
    for number in sorted(unused.get(name,()),reverse=True):
        del lines[number-1]
    s='\n'.join(lines)+'\n'
    before=ast.dump(ast.parse(s))
    for repeat in range(400):
        lines=s.splitlines()
        candidates={}
        depth=0
        for token in tokenize.generate_tokens(io.StringIO(s).readline):
            line,col=token.start
            if token.type==tokenize.OP:
                if token.string in '([{':
                    depth+=1
                    if depth and 15<col<73:
                        candidates.setdefault(line,[]).append((col+1,'open'))
                elif token.string in ')]}':
                    depth-=1
                elif token.string==',' and depth and 15<col<74:
                    candidates.setdefault(line,[]).append((col+1,'comma'))
            elif depth and token.type==tokenize.NAME and token.string in ('and','or','for','if') and 15<col<74:
                candidates.setdefault(line,[]).append((col,'word'))
        changed=False
        for index,line in enumerate(lines):
            if len(line)<=79:
                continue
            indent=len(line)-len(line.lstrip())
            if line.lstrip().startswith('#'):
                wrapped=textwrap.wrap(line.lstrip()[2:],width=77-indent)
                lines[index:index+1]=[' '*indent+'# '+w for w in wrapped]
                changed=True
                break
            choices=[(c,k) for c,k in candidates.get(index+1,[]) if c>indent+6]
            if not choices:
                continue
            commas=[c for c,k in choices if k=='comma']
            words=[c for c,k in choices if k=='word']
            point=max(commas or words or [c for c,k in choices])
            trial=lines[:index]+[line[:point].rstrip(),' '*(indent+4)+line[point:].lstrip()]+lines[index+1:]
            value='\n'.join(trial)+'\n'
            try:
                if ast.dump(ast.parse(value))!=before:
                    continue
            except SyntaxError:
                continue
            lines=trial
            changed=True
            break
        if not changed:
            break
        s='\n'.join(lines)+'\n'
    assert ast.dump(ast.parse(s))==before,name
    p.write_text(s)
