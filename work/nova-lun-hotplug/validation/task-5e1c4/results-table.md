# Recorded attempts

Exact commands, environment overrides and cwd are recorded before execution in commands.jsonl. Raw output is NAME.log. Counts overlap and must not be summed as unique tests.

| Attempt | Exit | Unit result |
|---|---:|---|
| initial-red | 1 | Ran 2 tests in 0.838s; FAILED (failures=1, errors=1) |
| placeholder-green | 0 | Ran 1 test in 0.523s; OK |
| initial-green-attempt1 | 1 | Ran 2 tests in 0.571s; FAILED (failures=1) |
| initial-green-attempt2 | 1 | Ran 2 tests in 0.563s; FAILED (errors=1) |
| initial-green-attempt3 | 1 | Ran 2 tests in 0.571s; FAILED (errors=1) |
| writer-boundaries-red | 0 | Ran 3 tests in 0.608s; OK |
| initial-green-attempt4 | 0 | Ran 1 test in 0.799s; OK |
| initial-firmware-red | 1 | Ran 1 test in 0.000s; FAILED (errors=1) |
| initial-firmware-green | 0 | Ran 9 tests in 0.694s; OK |
| valid-generic-candidate-red | 1 | Ran 1 test in 0.549s; FAILED (failures=1) |
| initial-source-green | 0 | Ran 5 tests in 1.003s; OK |
| adoption-capability-red | 1 | Ran 1 test in 0.640s; FAILED (failures=1) |
| adoption-capability-green-attempt1 | 1 | Ran 2 tests in 0.832s; FAILED (failures=1) |
| adoption-capability-diagnose | 1 | Ran 1 test in 0.632s; FAILED (failures=1) |
| adoption-capability-diagnose2 | 1 | Ran 1 test in 0.638s; FAILED (failures=1) |
| adoption-capability-diagnose3 | 1 | Ran 1 test in 0.614s; FAILED (failures=1) |
| adoption-capability-green-attempt2 | 0 | Ran 2 tests in 1.082s; OK |
| actual-first-startup-red | 1 |  |
| actual-first-startup-attempt2 | 1 | Ran 1 test in 0.454s; FAILED (errors=1) |
| actual-first-startup-attempt3 | 1 | Ran 1 test in 0.611s; FAILED (errors=1) |
| actual-first-startup-attempt4 | 1 | Ran 1 test in 0.449s; FAILED (errors=1) |
| actual-first-startup-attempt5 | 1 | Ran 1 test in 0.628s; FAILED (errors=1) |
| source-negatives | 0 | Ran 9 tests in 1.279s; OK |
| actual-first-startup-layout-diagnose | 1 | Ran 1 test in 0.492s; FAILED (failures=1) |
| actual-first-startup-attempt6 | 1 | Ran 1 test in 0.615s; FAILED (failures=1) |
| actual-first-startup-attempt7 | 0 | Ran 1 test in 1.237s; OK |
| actual-uefi-first-startup-red | 0 | Ran 1 test in 2.083s; OK |
| capability-contract-red | 1 | Ran 3 tests in 0.917s; FAILED (failures=3) |
| capability-contract-green | 1 | Ran 3 tests in 0.784s; FAILED (errors=2) |
| actual-local-roles-first | 1 | Ran 1 test in 1.204s; FAILED (errors=1) |
| capability-contract-green-corrected | 0 | Ran 3 tests in 0.789s; OK |
| actual-local-roles-corrected | 0 | Ran 1 test in 1.359s; OK |
| source-policy-readiness | 1 | Ran 3 tests in 2.033s; FAILED (failures=1) |
| accepted-source-red | 1 | Ran 1 test in 0.140s; FAILED (failures=1) |
| accepted-source-green | 0 | Ran 2 tests in 1.339s; OK |
| source-generation-red | 1 | Ran 1 test in 0.522s; FAILED (failures=1) |
| source-generation-green | 0 | Ran 1 test in 0.512s; OK |
| reserved-null-red | 1 | Ran 1 test in 0.502s; FAILED (failures=1) |
| initial-object-red | 1 | Ran 1 test in 0.513s; FAILED (failures=1) |
| source-controls-green | 1 | Ran 4 tests in 0.777s; FAILED (failures=1, errors=1) |
| source-controls-corrected | 1 | Ran 2 tests in 0.558s; FAILED (failures=1, errors=1) |
| source-controls-diagnose | 1 | Ran 2 tests in 1.425s; FAILED (errors=1) |
| ordinary-source-diagnose | 1 | Ran 1 test in 0.549s; FAILED (errors=1) |
| ordinary-topology-diagnose | 1 | Ran 1 test in 0.527s; FAILED (errors=1) |
| source-generation-corrected | 0 | Ran 16 tests in 4.525s; OK |
| shared-minimum-red | 1 | Ran 5 tests in 1.251s; FAILED (failures=5) |
| shared-minimum-green | 1 | Ran 5 tests in 1.213s; FAILED (failures=1) |
| final-source-controls | 0 | Ran 4 tests in 0.937s; OK |
| local-stop-contract-red | 1 | Ran 2 tests in 0.298s; FAILED (failures=1, errors=1) |
| local-stop-contract-green | 0 | Ran 2 tests in 0.276s; OK |
| adoption-fixture-capability | 1 | Ran 5 tests in 0.915s; FAILED (errors=2) |
| adoption-fixture-corrected | 1 | Ran 2 tests in 0.421s; FAILED (errors=2) |
| adoption-fixture-source-context | 0 | Ran 2 tests in 0.426s; OK |
| affected-cover | 1 | Ran 683 tests in 156.744s; FAILED (failures=3, errors=18) |
| changed-efw | 1 |  |
| changed-efw-corrected | 1 |  |
| changed-efw-final | 0 |  |
| cover-failure-followups | 1 | Ran 23 tests in 4.779s; FAILED (errors=1) |
| cover-last-fixture | 0 | Ran 1 test in 0.987s; OK |
| bios-cell-red | 1 | Ran 2 tests in 0.600s; FAILED (failures=2) |
| bios-cell-green | 0 | Ran 6 tests in 1.538s; OK |
| pre-freeze-efw | 1 |  |
| frozen-affected | 0 | Ran 277 tests in 53.841s; OK |
| frozen-compile-manifest | 0 |  |
| frozen-efw | 0 |  |
| original-unit-diffcheck | 0 |  |
| post-test-frozen-manifest | 0 |  |
| precommit-diffcheck | 0 |  |
| staged-original-diffcheck | 0 |  |
