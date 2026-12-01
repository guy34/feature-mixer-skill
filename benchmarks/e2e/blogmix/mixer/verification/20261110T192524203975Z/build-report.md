# Build verification

**Overall: passed** (app, code 9ed05108faaf...)

| check | category | status | detail |
|---|---|---|---|
| bandit | security | passed |  |
| configuration | configuration | warnings | 1 env var(s) read, 0 documented |
| dependencies | dependencies | passed | 3 declared, 3 import(s) satisfied |
| imports | imports | passed | 26 file(s) indexed |
| ruff | static-analysis | passed |  |
| security | security | passed | 0 confirmed high/critical, 0 potential (bandit merged) |
| syntax | syntax | passed | 11 python, 0 json, 1 toml file(s) parsed |
| tests | tests | passed | 46 passed, 0 failed in verified run 20261110T192514501714Z-df502e |

Not verified: nothing

- passing checks do not prove real-world integration reliability
- in-process checks read files; external tools ran only under approval
