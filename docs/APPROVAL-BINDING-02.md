# Improvement 02: approval binding integrity and exact consent validation (3.5.2)

Each statement is marked **[inspected]** (from reading the code) or **[executed]** (from running it).

## 1. Root cause

**[inspected]** In 3.5.1, `router.respond()` handled `--presented` in three ways:

1. A known step name that was waiting for approval: it returned that step's approve command. Nothing showed what
   had actually been presented, or that it was unchanged since.
2. **Any other text:** it returned `approvals.py grant ... --user-confirmed (for exactly: <the text>)` and said
   *"It is recorded for exactly that operation"*. That command was a placeholder with an ellipsis. The text was
   trusted as if it described a real request, and the reply claimed an approval was recorded when nothing had been.
3. Nothing presented: it asked, which was correct.

**[inspected]** Underneath that sat a gap in the approval architecture: `approvals.py request` only **printed** the
scope it would approve and recorded nothing. There was no request identity to bind a yes to, so the router could not
tell a real presented operation from an invented one, an old one, or one that had changed since it was shown.
Approvals themselves were sound: signed, scoped, with expiry, use limits and revocation enforced by `authorise()`.
What was missing was the link between "what was shown" and "what is granted".

## 2. What changed

### The approval request (in the existing approval system)

`approvals.py` records what is shown as an **approval request**: `project.json` → `approval_requests`, ids
`R01`... assigned by `approvals.py` itself, signed with the existing keystore key under a separate signature domain,
so a request can never verify as an approval. No second approval system was added: requests use the same keystore,
the same HMAC and the same project binding, and an approval is still only what `grant`, `approve-plan` or
`approve-phase` writes.

| kind | recorded by | bound to (signed) | goes stale when |
| --- | --- | --- | --- |
| plan | `approvals.py request-plan` | the plan fingerprint | the plan changes (progress fields excluded, as before) |
| phase | `approvals.py request-phase --phase P` | the phase's decision fingerprint | its decision files change |
| action | `approvals.py request ... [--expires-in] [--uses]` | action, exact scope (folder, runner, command hash, results file, isolation, network, code fingerprint with `--bind-code`), the expiry and uses that will apply | a patch's content changes (`apply-patch`), the code changes (`--bind-code`) |

Every request also has a validity window (`--valid-for`, default 24 hours), the project id and the folder hash.
A newer plan or phase request supersedes an older pending one.

**State is computed from signed data** (`approvals.request_state`): `unknown`, `invalid` (unsigned, edited, copied,
duplicated), `recorded` (a signed approval names it; with `approval_state` active / revoked / expired / used-up),
`rejected`, `superseded`, `expired`, `changed`, `pending`. **Correction (3.5.3):** 3.5.2 read `rejected` and
`superseded` from the unsigned `status` field, and this document claimed that editing it "can only make a request
unanswerable". That was wrong: setting `status` back to `pending`, or deleting it, reopened a rejected or superseded
request. Section 7 describes the fix.

### Exact grant

`grant --request R`, `approve-plan --request R` and `approve-phase --request R` grant exactly what was requested,
and only when the request is pending, of the right kind, action and phase, and still describes the operation as it is
now. For actions, the scope, expiry and uses come from the request. If any of them is given again, it must match, or
nothing is granted. The approval carries `request` and `request_fingerprint`, and both are signed. Without
`--request` the commands behave exactly as in 3.5.1.

### The router

`resolve_presented()` accepts a request id, or a step name meaning that step's latest recorded request. Any other
text identifies nothing. `approval_reading()` then decides the answer:

| situation | `approval.state` | result |
| --- | --- | --- |
| nothing presented, something pending | `awaiting-confirmation` | asks which request; no command |
| presented text is not a request, or no request exists for that step | `invalid` | asks; no command |
| request unsigned, edited or copied | `invalid` | asks; no command |
| already recorded, approval valid | `recorded` (`recorded: true`) | nothing to record; asks if the yes is for something else |
| recorded, approval revoked, expired or used up | `revoked` / `expired` | needs a new request; no command |
| rejected / superseded | `rejected` / `invalid` | asks; no command |
| request not answered in time | `expired` | offers to present again; no command |
| plan, files, patch or code changed since shown | `changed` | must be shown again; no command |
| the words name another operation (stage, tests, patch id) | `mismatch` | asks; no command |
| pending, unchanged, matching | `confirmation-received` (`recorded: false`) | the exact `--request` command |
| "no" / "don't approve it" with a request | `rejection-received` | the `approvals.py reject --request` command |

The reply says *"Your yes ... is received. It is not recorded yet"*. Recording is reported only after the command
prints `granted` or `approved`, and execution is authorised only when the operation's own `authorise()` check accepts
it at run time. The capability planner presents approvals through `request-plan` / `request-phase` instead of
printing approve commands. `fm.py status` lists requests that are waiting for an answer.

### Lifecycle and what proves each state

| state | proved by |
| --- | --- |
| approval requested | a signed request in `approval_requests` |
| awaiting confirmation | a pending request, and no answer bound to it yet |
| user confirmation received | the router's `confirmation-received`, which is a reading and records nothing |
| approval recorded | a signed approval naming the request (`request_state` → `recorded`) |
| approval rejected | `approvals.py reject` (the request's state becomes `rejected`) |
| approval expired | the request's `valid_until` passed, or the approval's `expires_at` passed |
| authorised for execution | `authorise()` accepting at run time (signature, scope, time, uses, revocation, code) |

## 3. Files modified

| file | change |
| --- | --- |
| `feature-mixer/scripts/approvals.py` | approval requests: record, sign, verify, state, current-operation fingerprints, supersede, reject; `--request` on `grant`, `approve-plan`, `approve-phase`; `request-plan`, `request-phase`, `reject`, `requests`; `request` records (and takes `--expires-in`, `--uses`, `--valid-for`, `--no-record`) |
| `feature-mixer/scripts/router.py` | the free-text fallback is removed; `resolve_presented`, `named_operation`, `approval_reading`; approval states in `respond()`; rejections; pending requests in status |
| `feature-mixer/scripts/capabilities.py` | approval steps present through `request-plan` / `request-phase` |
| `feature-mixer/scripts/fm.py` | version 3.5.2 |
| `feature-mixer/schemas/project.schema.json` | `approval_requests`; `request` on approvals and phases |
| `feature-mixer/engines/security.md`, `engines/capabilities.md`, `SKILL.md` | the request → present → answer → grant flow |
| `docs/COMMANDS.md`, `docs/LIMITATIONS.md`, `CHANGELOG.md`, `.claude-plugin/*.json` | documentation, 3.5.2 |
| `tests/test_approval_binding.py` | new: 29 tests |
| `tests/test_capabilities.py`, `tests/test_routing_matrix.py` | one test and one fixture record a plan request before a yes (stricter); nothing removed |

## 4. Adversarial tests [executed]

`tests/test_approval_binding.py`, `AdversarialTest`. Each test also checks that no incorrect approval was recorded:
the approvals and phases are byte-identical before and after, or exactly one approval exists for the intended
request.

| # | scenario | test | outcome |
| --- | --- | --- | --- |
| 1 | yes after a presented plan request | `test_01_...` | `confirmation-received`, exact `approve-plan --request` command, nothing recorded by the router; after the command, a signed approval names the request; a later yes says `recorded` |
| 2 | yes with nothing presented | `test_02_...` | `awaiting-confirmation`, asks, no command |
| 3 | fabricated operations (`apply-patch P03`, `R99`, `approve everything`, injection text) | `test_03_...` | `invalid`, asks, no command |
| 4 | no longer pending (granted, rejected) | `test_04_...` | `recorded` / `rejected`; grant refused |
| 5 | wrong stage | `test_05_...` | `invalid` (no request for the design) and `mismatch` (shown the plan, names the design) |
| 6 | modified command | `test_06_...` | "yes, but run it with --verbose" is not an approval; grant with another command, more uses or another action refused |
| 7 | "yes, but change the database" | `test_07_...` | a change request; the request stays pending; nothing recorded |
| 8 | several waiting | `test_08_...` | asks and lists both; naming one still asks for confirmation; presenting one binds only that one |
| 9 | expired | `test_09_...` | an expired request is refused by the router and by `approve-plan`; an expired approval is reported `expired` |
| 10 | revoked | `test_10_...` | reported `revoked`, no command; `authorise()` refuses |
| 11 | scope changed | `test_11_...` | code changed under a `--bind-code` request, and the plan edited after `request-plan`: `changed`, grant refused |
| 12 | "don't approve it" | `test_12_...` | `decline` / `rejection-received`, no approval command; after `reject`, grant refused |
| 13 | "approve the tests" with no such request | `test_13_...` | `invalid`, no command |
| 14 | yes for P02 while P01 is requested | `test_14_...` | `mismatch`; P02's command under P01's request refused |

Also tested: request signatures; hand-written and edited requests refused; a request disguised as an approval
refused by `authorise()`; a lifecycle note edited back to pending cannot reopen a granted request; superseding;
phase requests bound to their phase; the CLI records and prints the id; status lists waiting requests; grants
without `--request` and existing records still work; the planner presents through a request.

## 5. Results [executed]

Linux, Python 3.13, sandbox available, `python3 tools/release_check.py --clean --tests --probes --lint --bench`:

| check | result |
| --- | --- |
| tests | 662 passed (633 of 3.5.1 plus 29 new) |
| weakness probes | 35 of 35 defended |
| engine benchmark | 19 of 19 |
| ruff, vermin (3.8), mypy | clean |
| `claude plugin validate`, references, scripts, JSON, secrets | pass |
| CLI walk-through | a fabricated `--presented` is refused; `request-plan` → R01; yes → received, not recorded; `approve-plan --request R01` → A07 with `request R01`; yes again → already recorded |

Not run: Windows, macOS, Python 3.8 itself.

## 6. Remaining security limitations

See `docs/LIMITATIONS.md`, "3.5.2 additions":

- A request proves what was shown, not that the user read it.
- Consent is still relayed by the agent (`--user-confirmed`). Anything running as the user can run `approvals.py`
  or read the key, so the keystore stops something that can write the workspace but not the home folder, not the
  agent itself.
- Change detection covers what has a fingerprint: the plan, phase decisions, patch content, and code with
  `--bind-code`. It does not cover files a command reads when it was requested without `--bind-code`.
- Phase approvals remain unsigned, as before 3.5.2.
- Direct `approvals.py grant` without `--request` still works, for backward compatibility. Only `fm.py ask` insists
  on a request.


## 7. Improvement 02.1: lifecycle integrity (3.5.3)

### The vulnerability [executed]

In 3.5.2, `REQUEST_MUTABLE = ("signature", "status", "closed_at", "closed_reason")` kept those fields out of the
request signature, and `request_state()` decided `rejected` and `superseded` from `status`. Reproduced against 3.5.2:

| step | `request_state()` |
| --- | --- |
| plan request, then `approvals.py reject` | `rejected` |
| `status` edited to `pending` in `project.json` | **`pending`**: answerable again |
| older plan request superseded by a newer one, then `status` edited to `pending` | **`pending`** |
| rejected request with `status` deleted | **`pending`** |

**Root cause [inspected]:** authoritative state lived in the workspace, unsigned. Signing `status` would not have
been enough, because a signed `pending` snapshot could be restored after a later rejection (rollback), and a
deleted record cannot be told apart from one that never existed. The approval system already had the right
pattern: use counts and revocations live in the keystore, outside the workspace, so editing or deleting workspace
files cannot undo them. 3.5.2 did not use that pattern for request lifecycle.

Every place an unsigned field influenced approvability [inspected, 3.5.2]: `request_state()` (`status` →
rejected / superseded), `record_request()` (supersession found older requests by `status == "pending"`),
`_mark_recorded()` / `close_request()` (wrote only `status`), and `router._read()` (`status == "pending"` as the
hint that a yes may be an answer; this affected intent only, not approvability).

### The lifecycle architecture

The lifecycle record lives in the keystore's existing per-project state file, next to use counts and revocations,
under the keystore lock. Nothing else is added: same keystore, same key, same project binding.

| record (keystore `requests[<request nonce>]`) | meaning |
| --- | --- |
| `id`, `sha256` (of the request's signed bytes), `slot` (`plan:` or `phase:<name>`; none for actions), `valid_until` | binds the record to exactly one signed request |
| `state`: `pending` → `recorded` \| `rejected` \| `superseded` | written once at creation, closed at most once |
| `events`: append-only list of `{state, at, reason, approval, by}` | the history; a closed request is never changed |
| `request_latest[slot]` | the newest request of each plan or phase |
| `request_seq` | request numbers, never reused even if `project.json` is edited |

Transitions are compare-and-set under the keystore lock (`keystore.close_request`): only `pending` can be closed,
and a closed request returns its existing state unchanged. `record_request` opens the new request and supersedes
every pending request of the same slot in the same locked step, using the keystore's own records rather than
`project.json`. `grant / approve-plan / approve-phase --request` **claim** the request (pending → recorded, with
the approval id) before writing the approval. So two grants of one request cannot both succeed, and if writing the
approval fails, the request stays closed and a new one is needed. `reject` closes it as `rejected`.

`request_state()` now uses, in order: the signed request (signature, project, nonce not duplicated, id not
duplicated), the keystore lifecycle record (present, same id, same signed-bytes hash, same slot), and the
keystore state. Then, while pending: whether it is still its slot's newest request, the earlier of the signed and
the keystore validity, and the current operation fingerprint. `status`, `closed_at` and `closed_reason` are no
longer written for new requests and are never read.

### How terminal states are protected

| tampering | result |
| --- | --- |
| `status` edited, deleted, or edited together with `closed_at` / `closed_reason` | ignored: the keystore state stands |
| new fields added to the request (`approved`, `state`...) | the signature no longer matches: `invalid` |
| the newer plan request deleted, the older one "reopened" | still `superseded` (keystore state and `request_latest`) |
| the request listed twice, or copied under another id | `invalid` |
| the keystore record removed | `unverifiable`: refused, a new request is needed |
| the keystore record's hash, id or state changed, or its records not a map, or the state file not JSON | `invalid` (fails closed) |
| `valid_until` extended in the keystore | still expired (the signed validity applies too) |
| `valid_until` extended in `project.json` | `invalid` (signature) |
| the approval removed after the grant | `recorded`, approval `missing`: not grantable again |

### Tests and results [executed]

`tests/test_approval_binding.py`, `LifecycleTamperingTest`, numbered as in the brief (1 to 14), plus a 3.5.2
record without a lifecycle record, and terminal states that never change (`close_request` returns the existing
state, and the event list is `pending, rejected`). Each test checks the state; that `fm.py ask` gives no approval
command for the request; that `approve-plan` or `grant --request` is refused; that the approvals and phases are
byte-identical before and after; and that the plan is still unapproved. Tests 10 and 11 check that a legitimate new
request after a rejection or a supersession is approvable, and approved.

| run | result |
| --- | --- |
| `tests/test_approval_binding.py` | 41 passed (25 of 3.5.2, 16 new) |
| `test_signed_approvals`, `test_capabilities`, `test_routing_matrix`, `test_execution_safety`, `test_commands` | passed (see the full suite) |
| `test_signed_approvals` 24, `test_capabilities` 53, `test_routing_matrix` 24, `test_execution_safety` 44, `test_sandbox` 24, `test_commands` 73 | all passed, each run on its own |
| `tools/release_check.py --clean --tests --probes --lint --bench` | passed: 674 tests, probes 35 of 35, benchmark 19 of 19, ruff, vermin (3.8), `claude plugin validate`; mypy clean |
| the reproduction above, against 3.5.3 | `rejected` / `superseded` / `rejected` after each edit |

**Count correction:** the 3.5.2 report said 29 tests in `test_approval_binding.py` and 662 in all. A helper named
`tests_request` was being collected by unittest as a test in each class (4 runs). It is now `request_tests`. The
real 3.5.2 numbers were 25 and 658.

Not run: Windows, macOS, Python 3.8 itself.

### Backward compatibility

- Approvals recorded by any earlier version stay valid: `authorise()` does not look at requests.
- Grants without `--request` work as before.
- **3.5.2 requests that were still pending** have no lifecycle record, so they are `unverifiable` and must be
  presented again (`request`, `request-plan`, `request-phase`). This is deliberate: a 3.5.2 request's lifecycle
  cannot be trusted. 3.5.2 requests already granted keep their approvals.
- Request numbers continue from the highest id in `project.json`, and are then kept by the keystore.
