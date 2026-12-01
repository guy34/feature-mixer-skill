# Build verification

**Overall: failed** (app, code f9a2101dcbdb...)

| check | category | status | detail |
|---|---|---|---|
| configuration | configuration | warnings | 4 env var(s) read, 0 documented |
| dependencies | dependencies | failed | 2 declared, 2 import(s) satisfied |
| imports | imports | passed | 19 file(s) indexed |
| node-check | syntax | passed | 13 file(s) checked |
| security | security | passed | 0 confirmed high/critical, 0 potential |
| syntax | syntax | passed | 0 python, 2 json, 0 toml file(s) parsed |
| tests | tests | passed | 14 passed, 0 failed in verified run 20261111T191515469892Z-83a348 |

## dependencies: problems

- 'sqlite' imported by src/db.js is not declared

Not verified: nothing

- passing checks do not prove real-world integration reliability
- in-process checks read files; external tools ran only under approval
