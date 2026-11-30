# Task5e1d1 local validation evidence

This checkpoint covers managed stopped start/HARD and terminal boot publication.
Feature-enabled topology-free ordinary start/HARD remains an explicit owned hold;
required Task5e1d2 supplies its actual ordinary execution. Native readiness is
UNRUN. These source/unit results are not deployment or whole-d acceptance.

- `commands.jsonl`: exact argv, environment overrides and cwd recorded before
  each invocation, followed by exit status.
- `results.json` and `raw-sha256.txt`: individual results and hashes of every raw
  log, including failed attempts. Raw `.log` files remain localignored.
- `frozen-selectors.txt`: the final 87 individual affected tests, all passed.
- `frozen-files.txt` and `frozen-source-sha256.txt`: the 38 frozen Python files
  (36 Nova source/test files and two validation scripts). The manifest was prepared
  before the selection; check072 verified hashes/compilation during the frozen
  run, and check076 verified them afterward. Check073 also ran during selection.
- `run.py` and `verify-source.py`: recorder and read-only frozen verification.

Internal SDD work and the full report remain local and untracked:
`.superpowers/sdd/2026-11-10-nova-lun-hotplug/task-5e1d-report.md` and
`task-5e1d-work.md` in the same directory. Independent review must cover the full
original `dd627dafe4ce5a95b1f0db7a2f5c56847021f6b8..HEAD` range, including the
implementation and packaging commits. No overlapping-run test totals are added.
