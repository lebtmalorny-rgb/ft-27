# I3 existing-domain source association validation

| Run | Tests/time | Result/exit |
| --- | --- | --- |
| red | 5 / 1.066s | 5 errors / 1; fixture VIF Mock was not typed completed output |
| red-fixture-correction | 5 / 1.084s | 2 expected failures, 3 pass / 1; both bad source cases returned True |
| green | 5 / 1.055s | 5 pass / 0 |
| lint-first | changed Python paths | 2 E501 errors / 1; wrapped test patch context lines |
| cover | 50 / 12.213s | 50 pass / 0; one observer-focused covering selection |
| lint-final | 3 changed Python paths, existing E/F/W profile | pass / 0 |
| compile-final | 3 paths, in-memory compile | pass / 0 |
| diffcheck-final | original BASE through working tree | pass / 0 |

Exact argv/environment delta/cwd/exit: commands.jsonl. Raw stdout/stderr:
<run>.log, locally retained and ignored by repository log rules. Cover selectors
are expanded in the command record, with class/method selectors also stored in
cover-selectors.txt. No aggregate claim with previous overlapping runs. No real
socket or native-host operation was attempted in this I3 selection; prior batch
10000 denied binds remain disclosed in its socket-attempt-boundary.json.
