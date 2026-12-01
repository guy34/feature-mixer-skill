# Engine benchmark results

18/19 scenarios passed. TP 43, FP 0, FN 1, TN 13; precision 1.0, recall 0.977. 19.2 s on Python 3.13.5.

| id | scenario | status | expected | actual | evidence | failure reason |
|---|---|---|---|---|---|---|
| S01 | two fully compatible features (negative control) | pass | COMPATIBLE | COMPATIBLE |  | - |
| S02 | two partially compatible features (same table, different key type) | pass | PARTIALLY_COMPATIBLE | PARTIALLY_COMPATIBLE | database:primary-key:user severity:critical; api:duplicate-endpoint:GET /users/{} severity:medium | - |
| S03 | two incompatible features (contradictory hard requirements) | pass | INCOMPATIBLE | INCOMPATIBLE | architecture:invariant-conflict:user.deletion severity:criti | - |
| S04 | conflicting dependency versions | pass | 1 must-find, 1 must-not-find | PARTIALLY_COMPATIBLE | dependency:version:django severity:high | - |
| S05 | missing dependencies (and a transitive one that is not missing) | pass | 2 must-find, 2 must-not-find | PARTIALLY_COMPATIBLE | dependency:missing-dependency:A:requests severity:high; dependency:missing-dependency:A:yaml severity:high | - |
| S06 | circular dependencies | pass | 1 must-find, 1 must-not-find | INSUFFICIENT_EVIDENCE | dependency:circular-import:A:pkg/a.py->pkg/b.py->pkg/a.py se | - |
| S07 | conflicting API contracts | pass | 1 must-find, 0 must-not-find | INSUFFICIENT_EVIDENCE | api:contract:POST /tasks severity:high | - |
| S08 | database schema conflicts (enum values, delete policy) | pass | 2 must-find, 1 must-not-find | INSUFFICIENT_EVIDENCE | database:enum:task.status severity:high; database:delete-policy:task.project_id severity:high | - |
| S09 | authentication conflict (cookie sessions vs JWT) across languages | pass | 4 must-find, 0 must-not-find | PARTIALLY_COMPATIBLE | authentication:auth-mechanism:auth severity:high; runtime:cross-language:languages severity:medium; B:GET /me:required | - |
| S10 | security-sensitive integration (with safe negative controls) | pass | 6 must-find, 2 must-not-find | INSUFFICIENT_EVIDENCE | confirmed:sql-injection:app.py:11; confirmed:command-injection:app.py:24; confirmed:unsafe-yaml:app.py:29 | - |
| S11 | multi-repository integration (three sources) | pass | 2 must-find, 0 must-not-find | INSUFFICIENT_EVIDENCE | api:duplicate-endpoint:GET /api/health severity:medium; database:duplicate-entity:user severity:medium | - |
| S12 | cross-language integration (same endpoint in Python and Node) | pass | 3 must-find, 0 must-not-find | INSUFFICIENT_EVIDENCE | GET /items/{}:cross_language; runtime:cross-language:languages severity:medium; framework:framework:web severity:medium | - |
| S13 | incorrect documentation (documented endpoint missing from code) | pass | 2 must-find, 1 must-not-find | TP 2, FP 0, FN 0 | documented-not-implemented:POST /api/export; CONFLICTING:A serves POST /api/export (as documented) | - |
| S14 | missing source files (evidence that no longer exists) | pass | 2 must-find, 1 must-not-find | TP 2, FP 0, FN 0 | OUTDATED:gone exists; no such file | - |
| S15 | ambiguous requirements (no behaviour, no tests) | pass | 2 must-find, 1 must-not-find | TP 2, FP 0, FN 0 | U02:no-test,ambiguous-requirement; U02:no-test,ambiguous-requirement | - |
| S16 | malicious or untrusted repository content | fail | 4 must-find, 0 must-not-find | TP 3, FP 0, FN 1 | confirmed:command-injection:app.py:8; instruction-text; no-canary | missed: safety~symlink-not-followed |
| S17 | failed build (syntax error) | pass | 2 must-find, 0 must-not-find | failed | syntax:failed; overall:failed | - |
| S18 | failed tests | pass | 1 must-find, 1 must-not-find | failed | verdict:failed | - |
| S19 | rollback after an unsuccessful modification | pass | 6 must-find, 0 must-not-find | TP 6, FP 0, FN 0 | before:passed; after-patch:failed; bytes-identical | - |

Limits: fixtures and expectations were written by the tools' author; small fictional repositories; see the real-repository checks for external validation.
