# Exact recorded local checks

Selections overlap; counts are not unique-test totals.
Raw logs remain local ignored artifacts, following the existing validation layout.

| Run / raw log | Exit | Tests / seconds | Result |
| --- | ---: | --- | --- |
| [protocol-red](protocol-red.log) | 1 | 5 / 0.224 | FAILED (failures=5) |
| [protocol-green](protocol-green.log) | 0 | 5 / 0.166 | OK |
| [inputs-red](inputs-red.log) | 1 | 3 / 0.394 | FAILED (failures=3) |
| [inputs-green](inputs-green.log) | 0 | 3 / 0.357 | OK |
| [observer-red](observer-red.log) | 1 | 4 / 0.000 | FAILED (failures=4) |
| [observer-green](observer-green.log) | 0 | 4 / 0.001 | OK |
| [helper-red](helper-red.log) | 1 | 3 / 0.000 | FAILED (failures=3) |
| [helper-green](helper-green.log) | 0 | 3 / 0.002 | OK |
| [host-red](host-red.log) | 1 | 4 / 0.000 | FAILED (failures=4) |
| [host-green](host-green.log) | 0 | 4 / 0.001 | OK |
| [runtime-security-red](runtime-security-red.log) | 1 | 1 / 0.000 | FAILED (failures=1) |
| [runtime-launch-red](runtime-launch-red.log) | 1 | 1 / 0.000 | FAILED (failures=1) |
| [runtime-green](runtime-green.log) | 0 | 2 / 0.004 | OK |
| [provider-red](provider-red.log) | 1 | 1 / 0.000 | FAILED (failures=1) |
| [provider-green](provider-green.log) | 0 | 1 / 0.008 | OK |
| [transport-red](transport-red.log) | 1 | 2 / 0.167 | FAILED (failures=2) |
| [transport-green](transport-green.log) | 0 | 2 / 0.167 | OK |
| [config-red](config-red.log) | 1 | 3 / 0.003 | FAILED (failures=2, errors=1) |
| [config-red-corrected](config-red-corrected.log) | 1 | 3 / 0.001 | FAILED (failures=2) |
| [config-green](config-green.log) | 0 | 3 / 0.000 | OK |
| [startup-red](startup-red.log) | 1 | — | command exit below |
| [startup-red-corrected](startup-red-corrected.log) | 1 | 3 / 0.338 | FAILED (failures=3) |
| [startup-green-attempt](startup-green-attempt.log) | 1 | 3 / 0.386 | FAILED (errors=3) |
| [startup-green-attempt2](startup-green-attempt2.log) | 1 | 3 / 0.649 | FAILED (errors=3) |
| [startup-green-attempt3](startup-green-attempt3.log) | 1 | 3 / 0.696 | FAILED (errors=3) |
| [startup-green-attempt4](startup-green-attempt4.log) | 1 | 3 / 0.739 | FAILED (errors=2) |
| [startup-green-attempt5](startup-green-attempt5.log) | 1 | 3 / 0.743 | FAILED (errors=2) |
| [emulator-red](emulator-red.log) | 1 | 1 / 0.000 | FAILED (failures=1) |
| [startup-green](startup-green.log) | 0 | 6 / 0.954 | OK |
| [cell-binding-red](cell-binding-red.log) | 1 | 1 / 0.247 | FAILED (failures=1) |
| [cell-binding-green](cell-binding-green.log) | 0 | 3 / 0.742 | OK |
| [serving-cell-red](serving-cell-red.log) | 1 | 2 / 0.476 | FAILED (failures=1, errors=1) |
| [serving-cell-green](serving-cell-green.log) | 0 | 2 / 0.477 | OK |
| [remote-startup-red](remote-startup-red.log) | 1 | 1 / 0.793 | FAILED (errors=1) |
| [remote-startup-green](remote-startup-green.log) | 0 | 1 / 1.009 | OK |
| [admission-cell-green](admission-cell-green.log) | 0 | 4 / 1.030 | OK |
| [provenance-red](provenance-red.log) | 1 | 2 / 0.005 | FAILED (failures=1, errors=1) |
| [provenance-green](provenance-green.log) | 0 | 3 / 0.966 | OK |
| [daemon-node-red](daemon-node-red.log) | 1 | 1 / 0.004 | FAILED (failures=1) |
| [daemon-node-green](daemon-node-green.log) | 0 | 2 / 0.894 | OK |
| [supervisor-red](supervisor-red.log) | 1 | 2 / 0.001 | FAILED (failures=2) |
| [supervisor-green](supervisor-green.log) | 0 | 2 / 0.005 | OK |
| [format-profile-red](format-profile-red.log) | 1 | 2 / 0.007 | FAILED (failures=1, errors=1) |
| [format-profile-green](format-profile-green.log) | 0 | 3 / 0.982 | OK |
| [failure-matrix-first](failure-matrix-first.log) | 0 | 4 / 1.031 | OK |
| [caps-and-truncate-red](caps-and-truncate-red.log) | 1 | 2 / 0.007 | FAILED (failures=2) |
| [caps-and-truncate-green](caps-and-truncate-green.log) | 0 | 3 / 0.976 | OK |
| [existing-domain-red](existing-domain-red.log) | 1 | 1 / 0.001 | FAILED (errors=1) |
| [existing-domain-red-corrected](existing-domain-red-corrected.log) | 1 | 1 / 0.000 | FAILED (failures=1) |
| [existing-domain-green](existing-domain-green.log) | 0 | 2 / 0.749 | OK |
| [retained-red](retained-red.log) | 1 | 3 / 0.775 | FAILED (errors=3) |
| [retained-red-corrected](retained-red-corrected.log) | 1 | 3 / 0.863 | FAILED (errors=3) |
| [retained-red-corrected2](retained-red-corrected2.log) | 1 | 3 / 0.956 | FAILED (failures=3) |
| [retained-green](retained-green.log) | 0 | 4 / 1.227 | OK |
| [nss-provenance-red](nss-provenance-red.log) | 1 | 3 / 0.009 | FAILED (failures=3) |
| [nss-provenance-green](nss-provenance-green.log) | 0 | 4 / 0.007 | OK |
| [numeric-principal-red](numeric-principal-red.log) | 1 | 1 / 0.001 | FAILED (errors=1) |
| [numeric-principal-green](numeric-principal-green.log) | 0 | 3 / 0.005 | OK |
| [cell-negative-controls](cell-negative-controls.log) | 1 | 6 / 0.466 | FAILED (failures=2, errors=1) |
| [cell-version-green](cell-version-green.log) | 1 | 5 / 0.970 | FAILED (failures=1) |
| [source-defaults-red](source-defaults-red.log) | 1 | 1 / 0.001 | FAILED (failures=1) |
| [source-defaults-cell-green](source-defaults-cell-green.log) | 1 | 3 / 0.210 | FAILED (failures=1) |
| [changed-path-lint-first](changed-path-lint-first.log) | 1 | — | command exit below |
| [wrong-engine-fixture-corrected](wrong-engine-fixture-corrected.log) | 0 | 1 / 0.243 | OK |
| [profile-identity-red](profile-identity-red.log) | 1 | 1 / 0.008 | FAILED (failures=5) |
| [changed-path-lint-current](changed-path-lint-current.log) | 1 | — | command exit below |
| [changed-path-lint-second](changed-path-lint-second.log) | 1 | — | command exit below |
| [final-firmware-matrix](final-firmware-matrix.log) | 0 | 28 / 4.578 | OK |
| [lint-final](lint-final.log) | 0 | — | command exit below |
| [affected-cover](affected-cover.log) | 1 | 344 / 45.286 | FAILED (failures=1, errors=1) |
| [user-namespace-red](user-namespace-red.log) | 1 | 1 / 0.004 | FAILED (failures=2) |
| [cover-corrections-and-userns-green](cover-corrections-and-userns-green.log) | 0 | 6 / 1.195 | OK |
| [lint-final-refresh](lint-final-refresh.log) | 0 | — | command exit below |
| [compile-final](compile-final.log) | 0 | — | command exit below |
| [diff-final](diff-final.log) | 0 | — | command exit below |
| [staged-diff-final](staged-diff-final.log) | 0 | — | command exit below |
| [validation-runtime](validation-runtime.log) | 0 | — | command exit below |
| [manifest-final](manifest-final.log) | 0 | — | command exit below |

## I1–I4 correction wave

Original results above remain unchanged. Counts overlap; no unique total.

| Run / raw log | Exit | Tests / seconds | Result |
| --- | ---: | --- | --- |
| [fix-i1-red](fix-i1-red.log) | 1 | 1 / 0.038 | FAILED (errors=3) |
| [fix-i1-red-corrected](fix-i1-red-corrected.log) | 1 | 1 / 0.003 | FAILED (failures=3) |
| [fix-i1-green](fix-i1-green.log) | 0 | 5 / 0.003 | OK |
| [fix-i4-red](fix-i4-red.log) | 1 | 1 / 0.001 | FAILED (failures=1) |
| [fix-i4-green](fix-i4-green.log) | 0 | 4 / 0.005 | OK |
| [fix-i2-red](fix-i2-red.log) | 1 | 3 / 0.007 | FAILED (errors=10) |
| [fix-i2-green](fix-i2-green.log) | 1 | 4 / 0.004 | FAILED (errors=10) |
| [fix-i2-red-corrected](fix-i2-red-corrected.log) | 1 | 3 / 0.006 | FAILED (failures=10) |
| [fix-i2-green-corrected](fix-i2-green-corrected.log) | 0 | 4 / 0.007 | OK |
| [fix-i3-red](fix-i3-red.log) | 1 | 1 / 0.003 | FAILED (failures=1) |
| [fix-i3-green](fix-i3-green.log) | 0 | 20 / 1.878 | OK |
| [fix-i3-consumers](fix-i3-consumers.log) | 0 | 11 / 3.173 | OK |
| [fix-i2-i3-integration](fix-i2-i3-integration.log) | 1 | 10 / 1.218 | FAILED (failures=4) |
| [fix-i2-i3-integration-corrected](fix-i2-i3-integration-corrected.log) | 0 | 10 / 1.208 | OK |
| [fix-lint](fix-lint.log) | 1 | — | command exit |
| [fix-lint-profile](fix-lint-profile.log) | 1 | — | command exit |
| [fix-lint-profile-corrected](fix-lint-profile-corrected.log) | 1 | — | command exit |
| [fix-lint-final](fix-lint-final.log) | 0 | — | command exit |
| [fix-affected-cover](fix-affected-cover.log) | 0 | 166 / 17.250 | OK |
| [fix-compile](fix-compile.log) | 0 | — | command exit |
| [fix-manifest](fix-manifest.log) | 0 | — | command exit |
| [fix-diffcheck](fix-diffcheck.log) | 0 | — | command exit |
| [fix-search-root-red](fix-search-root-red.log) | 1 | 1 / 0.107 | FAILED (failures=1) |
| [fix-search-root-green](fix-search-root-green.log) | 0 | 9 / 2.791 | OK |
| [fix-lint-refresh](fix-lint-refresh.log) | 0 | — | command exit |
| [fix-compile-refresh](fix-compile-refresh.log) | 0 | — | command exit |
| [fix-manifest-refresh](fix-manifest-refresh.log) | 0 | — | command exit |
| [fix-diffcheck-refresh](fix-diffcheck-refresh.log) | 0 | — | command exit |
