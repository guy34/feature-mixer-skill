# TagNotes: security audit

Project FM-b6cfaf5c73 · generated 2026-11-13T19:28:34+00:00 by `fm.py report security-audit` from the workspace files named below. Edit those files, not this one.

Findings from `security_audit.py` on the built app (`build/app-security-audit.json`), confirmed vs potential.

No findings.

## Cross-user access to check

Member-only routes that change a record named in the URL: each needs a test that another member is refused.
- none

## Not checked here

- Dependency vulnerabilities: only when a dependency audit ran under approval (`build/dependency-audit.json`): not run
