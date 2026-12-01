# Build verification

**Overall: incomplete** (app, code 4327c831ffcf...)

| check | category | status | detail |
|---|---|---|---|
| bandit | security | passed |  |
| configuration | configuration | warnings | 1 env var(s) read, 0 documented |
| dependencies | dependencies | passed | 3 declared, 3 import(s) satisfied |
| imports | imports | passed | 25 file(s) indexed |
| ruff | static-analysis | passed |  |
| security | security | passed | 0 confirmed high/critical, 0 potential (bandit merged) |
| syntax | syntax | passed | 11 python, 0 json, 1 toml file(s) parsed |
| tests | tests | not-run | no verified test run (run_tests.py then verify_tests.py) |

Not verified: tests

- passing checks do not prove real-world integration reliability
- in-process checks read files; external tools ran only under approval
