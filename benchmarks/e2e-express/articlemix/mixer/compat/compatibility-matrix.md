# Compatibility matrix

**Verdict: INSUFFICIENT_EVIDENCE** (risk 14.5/100, low). Apps: A, B.

- Core dimensions without evidence: dependency

| dimension | status | open | evidence per source |
|---|---|---|---|
| api (core) | compatible | - | A: yes (routes or API spec); B: yes (routes or API spec) |
| data_structures | compatible | - | A: n/a (no models found); B: yes (models/schemas) |
| database (core) | compatible | - | A: n/a (no database use found); B: yes (tables/models) |
| authentication (core) | adaptable | - | A: yes (auth mechanism found); B: yes (auth mechanism found) |
| authorization | compatible | - | A: yes (route-level auth facts); B: yes (route-level auth facts) |
| framework (core) | compatible | - | A: yes (frameworks found); B: n/a (its features are rebuilt, not reused (menu strategies), so its stack does not constrain the merged app) |
| runtime (core) | compatible | - | A: yes (languages found); B: n/a (its features are rebuilt, not reused (menu strategies), so its stack does not constrain the merged app) |
| dependency (core) | insufficient-evidence | - | A: no (dep_graph.py has no manifest for this source); B: n/a (its features are rebuilt, not reused (menu strategies), so its stack does not constrain the merged app) |
| architecture | compatible | - | A: yes (architecture fingerprint); B: yes (architecture fingerprint) |
| security | adaptable | - | A: yes (security_audit.py ran); B: yes (security_audit.py ran) |
| performance | compatible | - | A: yes (heuristics over code facts); B: yes (heuristics over code facts) |
| deployment | compatible | - | A: n/a (no deployment descriptor); B: yes (deployment descriptors) |

## Conflicts

## Risk score

14.5 (low): open_conflicts 0, evidence_gaps 5, security 9.5, incompatibility 0

## Limits

- code facts for JS/TS, Go and Java are lexical; Python is parsed; see code_intel.py
- a dimension marked compatible means nothing was found in the evidence listed, not that the features were run together
- performance findings are heuristics over code facts, not measurements
