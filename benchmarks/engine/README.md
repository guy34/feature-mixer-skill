# Engine benchmark (3.0)

Deterministic checks of the 3.0 tools. Nothing here calls a model.

```bash
python3 benchmarks/engine/run_engine_bench.py            # 19 scenarios -> RESULTS.json / RESULTS.md
python3 benchmarks/engine/realworld.py --repos <dir>     # five public repositories, cloned at the commits listed in the script
```

`run_engine_bench.py` writes small fictional repositories to a temporary
folder per scenario, runs the tools, and compares what they report with what
the scenario expects: findings that must be reported (misses are false
negatives) and findings that must not be (hits are false positives), plus
verdicts and states such as "rollback restores every byte". Scenarios that run
tests or apply patches grant their own approvals as a stand-in for the user,
in the throw-away workspace.

`realworld.py` checks routes, methods, prefixes, auth per route and table
keys against answers written by reading the code. Two repositories
(microblog, node-express-realworld-example-app) were held out until the
extractor was finished; their first run is recorded in the script and in
`RESULTS-realworld.json`.

Limits: the same author wrote the tools, the scenarios and the expectations.
The scenarios show the tools behave as specified; the real-repository check is
the closer measure of real-world accuracy, and it is small.
