# Security audit

Confirmed (not counting test/example code): medium 3

Potential: medium 2, low 1

| class | severity | rule | where | title |
|---|---|---|---|---|
| confirmed | medium | fallback-secret | src/app/routes/auth/auth.ts:16 | JWT_SECRET falls back to a literal |
| confirmed | medium | fallback-secret | src/app/routes/auth/auth.ts:21 | JWT_SECRET falls back to a literal |
| confirmed | medium | fallback-secret | src/app/routes/auth/token.utils.ts:4 | JWT_SECRET falls back to a literal |
| potential | medium | container-root | Dockerfile:1 | container runs as root (no USER instruction) |
| potential | medium | unauthenticated-state-change | src/app/routes/auth/auth.controller.ts:14 | POST /api/users has no auth marker |
| potential | low | cors-open | src/main.ts:13 | cors() with defaults (any origin) |

## Limits

- confirmed means the weak construct is in the code; exploitability is not shown by running it
- Python taint is followed inside one function only
- JavaScript / TypeScript are read line by line and by tokens, not parsed
- known vulnerabilities in dependencies come only from audit tools you ran (--tool-json)
- findings in test, fixture, example and docs folders are listed but not counted
