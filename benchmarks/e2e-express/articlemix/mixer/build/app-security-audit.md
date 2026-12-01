# Security audit

Confirmed (not counting test/example code): 

Potential: none

| class | severity | rule | where | title |
|---|---|---|---|---|
| confirmed (test code) | high | hardcoded-secret | test/helpers.js:9 | literal secret in code |
| confirmed (test code) | medium | hardcoded-secret | test/sessions.test.js:15 | literal password in code |
| confirmed (test code) | medium | hardcoded-secret | test/sessions.test.js:39 | literal password in code |
| confirmed (test code) | medium | hardcoded-secret | test/sessions.test.js:41 | literal password in code |

## Limits

- confirmed means the weak construct is in the code; exploitability is not shown by running it
- Python taint is followed inside one function only
- JavaScript / TypeScript are read line by line and by tokens, not parsed
- known vulnerabilities in dependencies come only from audit tools you ran (--tool-json)
- findings in test, fixture, example and docs folders are listed but not counted
