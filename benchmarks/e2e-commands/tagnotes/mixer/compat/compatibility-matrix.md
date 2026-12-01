# Compatibility matrix

**Verdict: COMPATIBLE** (risk 0.0/100, low). Apps: A, B.


| dimension | status | open | evidence per source |
|---|---|---|---|
| api (core) | not-applicable | - | A: n/a (no HTTP surface found); B: n/a (no HTTP surface found) |
| data_structures | compatible | - | A: yes (models/schemas); B: yes (models/schemas) |
| database (core) | compatible | - | A: yes (tables/models); B: yes (tables/models) |
| authentication (core) | compatible | - | A: yes (auth mechanism found); B: yes (auth mechanism found) |
| authorization | compatible | - | A: yes (route-level auth facts); B: yes (route-level auth facts) |
| framework (core) | compatible | - | A: yes (frameworks found); B: n/a (its features are rebuilt, not reused (menu strategies), so its stack does not constrain the merged app) |
| runtime (core) | compatible | - | A: yes (languages found); B: n/a (its features are rebuilt, not reused (menu strategies), so its stack does not constrain the merged app) |
| dependency (core) | compatible | - | A: yes (manifest or lockfile read); B: n/a (its features are rebuilt, not reused (menu strategies), so its stack does not constrain the merged app) |
| architecture | adaptable | - | A: yes (architecture fingerprint); B: yes (architecture fingerprint) |
| security | compatible | - | A: yes (security_audit.py ran); B: yes (security_audit.py ran) |
| performance | compatible | - | A: yes (heuristics over code facts); B: yes (heuristics over code facts) |
| deployment | not-applicable | - | A: n/a (no deployment descriptor); B: n/a (no deployment descriptor) |

## Conflicts

## Risk score

0.0 (low): open_conflicts 0, evidence_gaps 0, security 0.0, incompatibility 0

## Limits

- code facts for JS/TS, Go and Java are lexical; Python is parsed; see code_intel.py
- a dimension marked compatible means nothing was found in the evidence listed, not that the features were run together
- performance findings are heuristics over code facts, not measurements
