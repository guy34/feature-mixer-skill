# Build verification

**Overall: passed** (app, code 19ebaf4253ec...)

| check | category | status | detail |
|---|---|---|---|
| bandit | security | passed |  |
| configuration | configuration | passed | 2 env var(s) read, 2 documented |
| dependencies | dependencies | passed | 0 declared, 0 import(s) satisfied |
| imports | imports | passed | 14 file(s) indexed |
| ruff | static-analysis | passed |  |
| security | security | passed | 0 confirmed high/critical, 0 potential (bandit merged) |
| syntax | syntax | passed | 10 python, 0 json, 1 toml file(s) parsed |
| tests | tests | passed | 11 passed, 0 failed in verified run 20261113T192833394486Z-091e7e |

Not verified: nothing

- passing checks do not prove real-world integration reliability
- in-process checks read files; external tools ran only under approval
