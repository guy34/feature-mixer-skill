# Security audit

Confirmed (not counting test/example code): medium 1

Potential: none

| class | severity | rule | where | title |
|---|---|---|---|---|
| confirmed | medium | hardcoded-secret | flaskr/__init__.py:11 | literal value passed as SECRET_KEY |

## Limits

- confirmed means the weak construct is in the code; exploitability is not shown by running it
- Python taint is followed inside one function only
- JavaScript / TypeScript are read line by line and by tokens, not parsed
- known vulnerabilities in dependencies come only from audit tools you ran (--tool-json)
- findings in test, fixture, example and docs folders are listed but not counted
