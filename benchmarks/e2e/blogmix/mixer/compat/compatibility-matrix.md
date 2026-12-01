# Compatibility matrix

**Verdict: COMPATIBLE** (risk 1.5/100, low). Apps: A, B.


| dimension | status | open | evidence per source |
|---|---|---|---|
| api (core) | adaptable | - | A: yes (routes or API spec); B: yes (routes or API spec) |
| data_structures | adaptable | - | A: yes (models/schemas); B: yes (models/schemas) |
| database (core) | adaptable | - | A: yes (tables/models); B: yes (tables/models) |
| authentication (core) | adaptable | - | A: yes (auth mechanism found); B: yes (auth mechanism found) |
| authorization | adaptable | - | A: yes (route-level auth facts); B: yes (route-level auth facts) |
| framework (core) | compatible | - | A: yes (frameworks found); B: n/a (its features are rebuilt, not reused (menu strategies), so its stack does not constrain the merged app) |
| runtime (core) | compatible | - | A: yes (languages found); B: n/a (its features are rebuilt, not reused (menu strategies), so its stack does not constrain the merged app) |
| dependency (core) | adaptable | - | A: yes (manifest or lockfile read); B: n/a (its features are rebuilt, not reused (menu strategies), so its stack does not constrain the merged app) |
| architecture | adaptable | - | A: yes (architecture fingerprint); B: yes (architecture fingerprint) |
| security | compatible | - | A: yes (security_audit.py ran); B: yes (security_audit.py ran) |
| performance | compatible | - | A: yes (heuristics over code facts); B: yes (heuristics over code facts) |
| deployment | compatible | - | A: n/a (no deployment descriptor); B: yes (deployment descriptors) |

## Conflicts

## Risk score

1.5 (low): open_conflicts 0, evidence_gaps 0, security 1.5, incompatibility 0

## Limits

- code facts for JS/TS, Go and Java are lexical; Python is parsed; see code_intel.py
- a dimension marked compatible means nothing was found in the evidence listed, not that the features were run together
- performance findings are heuristics over code facts, not measurements
