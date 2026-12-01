# Security audit

Confirmed (not counting test/example code): medium 1

Potential: high 1, medium 2

| class | severity | rule | where | title |
|---|---|---|---|---|
| confirmed | medium | fallback-secret | config.py:9 | SECRET_KEY falls back to a literal when the environment does not set it |
| potential | high | command-injection | app/cli.py:20 | shell command built at run time |
| potential | medium | container-root | Dockerfile:1 | container runs as root (no USER instruction) |
| potential | medium | unauthenticated-state-change | app/api/users.py:45 | POST /api/users has no auth marker |

## Limits

- confirmed means the weak construct is in the code; exploitability is not shown by running it
- Python taint is followed inside one function only
- JavaScript / TypeScript are read line by line and by tokens, not parsed
- known vulnerabilities in dependencies come only from audit tools you ran (--tool-json)
- findings in test, fixture, example and docs folders are listed but not counted
