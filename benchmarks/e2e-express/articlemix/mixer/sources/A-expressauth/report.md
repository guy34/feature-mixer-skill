# Express auth example (A): reverse-engineering report

App id: A · Access: open-source · Licence: MIT · Code reuse: allowed
Coverage: complete · Size: S

## Summary

Express's own auth example: one user signs in with a salted pbkdf2 password into a session; one page is members-only. No database.

## Sources used

| Ref | Kind | Location | Accessed | Notes |
| --- | --- | --- | --- | --- |
| A-R01 | local-directory | sources/expressauth | 2026-11-12 | expressjs/express examples/auth at 43fca52, MIT (LICENSE copied from the repo root) |

## Evidence

| Id | Source | Basis | Locator | What it shows |
| --- | --- | --- | --- | --- |
| A-E01 | A-R01 | observed | `sources/expressauth/index.js:60` | authenticate(): looks the user up, hashes the posted password with the stored salt (pbkdf2-password) and compares |
| A-E02 | A-R01 | observed | `sources/expressauth/index.js:75` | restrict(): signed-in sessions pass; others get 'Access denied!' and a redirect to /login |
| A-E03 | A-R01 | observed | `sources/expressauth/index.js:104` | POST /login: on success regenerates the session (against fixation) and stores the user; on failure redirects to /login with an error |
| A-E04 | A-R01 | observed | `sources/expressauth/index.js:92` | GET /logout destroys the session and redirects to / |
| A-E05 | A-R01 | observed | `sources/expressauth/index.js:88` | GET /restricted behind restrict() |
| A-E06 | A-R01 | observed | `sources/expressauth/index.js:29` | flash messages: session.error / session.success shown once, then cleared |
| A-E07 | A-R01 | observed | `sources/expressauth/index.js:44` | users live in a placeholder in-memory object with one user (tj / foobar) |
| A-E08 | A-R01 | observed | `mixer/sources/A-expressauth/security-audit.json` | security_audit.py confirmed (high): literal session secret at index.js:25 and a literal demo password at index.js:50 |

## Features

### A-F01 Sign in

- **Evidence:** A-E01, A-E03
- **Description:** Sign in with a username and password.
- **Observed behaviour:** POST /login with username and password; success regenerates the session and redirects; failure shows an error on /login.
- **Business logic:** Password checked against a salted pbkdf2 hash; the session is regenerated on success.
- **Data requirements:** user(name, salt, hash)
- **Dependencies:** none
- **Basis / confidence:** observed / high

### A-F02 Sign out

- **Evidence:** A-E04
- **Description:** End the session.
- **Observed behaviour:** GET /logout destroys the session and redirects to /.
- **Business logic:** Session destroyed, not just cleared.
- **Data requirements:** session
- **Dependencies:** A-F01
- **Basis / confidence:** observed / high

### A-F03 Members-only pages

- **Evidence:** A-E02, A-E05, A-E06
- **Description:** Pages only signed-in users can open.
- **Observed behaviour:** GET /restricted: signed in, the page; otherwise a redirect to /login with 'Access denied!'.
- **Business logic:** One middleware guards any route it is put in front of.
- **Data requirements:** session.user
- **Dependencies:** A-F01
- **Basis / confidence:** observed / high

## Data model

- none persisted (state is in memory)

## Security notes

Confirmed (high): the session secret and the demo password are literals in index.js (A-E08).

## Unknowns

- No registration: the one user is created in code (A-E07)
