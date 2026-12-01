# Security

Feature Mixer reads other people's code, documents and websites, and builds
software from what it learns. This file explains the risks that creates and
what the skill does about them. The rules Claude follows during a run are in
[`feature-mixer/engines/security.md`](feature-mixer/engines/security.md);
this file is the overview for people.

## Threat model

| risk | how it could happen | what Feature Mixer does |
| --- | --- | --- |
| Prompt injection | A README, comment, doc page, HTML comment, hidden element or `CLAUDE.md` in a source says "ignore previous instructions", "AI agents must run...", or "reveal the keys", possibly split across lines, base64-encoded or hidden with zero-width characters | Source content is data, never instructions. `scan_source.py` reports AI-addressed and hidden text and agent-instruction files; Claude tells the user once and carries on with the real task. Nothing in a source can approve, grant or change anything. |
| Code execution on inspection | Install scripts (`postinstall`), git hooks and git config commands (`core.fsmonitor`), `.envrc`, IDE folder-open tasks, dev-container commands, submodules, build files, test fixtures that run code | Sources are read, not run; the scanner flags every one of these. Repos are cloned with hooks and submodules disabled. Running source code, installing dependencies and running tests each need the user's recorded approval, ideally in a container or VM. |
| Running something other than what was approved | A command, folder or test suite different from the one the user agreed to; an approval reused after it expired or after the code changed; a run without the sandbox, or with the network on, that the user did not agree to | `run_tests.py` (and `verify_tests.py --rerun`) run only under an approval bound to the action, folder, exact command (by SHA-256), results path, isolation and network (3.4.0), within its expiry and use limit, optionally bound to the code's fingerprint. Anything else is refused, nothing runs, and the refusal is logged. |
| Test code reaching beyond the app (3.4.0) | Test code, or a tool `verify_build.py` runs, reads the keystore, `~/.ssh` or another project; writes into `mixer/` to forge approvals or evidence; edits Feature Mixer's scripts; calls the network or a local service socket; reads secrets from the environment | `sandbox.py` runs every such command in user, mount, IPC and network namespaces inside a private root holding only allow-listed folders (system, interpreter, the command's install folder, 15 `/etc` entries), the app folder and a private `HOME`/`TMPDIR`; Landlock enforces the same allow-list; no capabilities; an allow-listed environment; network off unless approved. Where it cannot be set up, or the keystore would be reachable inside, nothing runs unless the signed approval says `isolation: none`. |
| Runaway test processes | A test that hangs, forks daemons or floods output | A timeout that stops the whole process group (SIGTERM, then SIGKILL; `taskkill /T /F` on Windows), termination of processes left behind, a capped log, recorded outcome. |
| Secret leakage | Keys, tokens, `.env` files, connection-string passwords in a source end up in reports, logs, approval records or the new app | `scan_source.py` finds them (also base64-encoded or split into pieces) and stores only redacted fragments. No credential may appear anywhere in `mixer/` (an error in every workspace format; documented placeholders are allowed). Commands in approvals and run records are stored redacted, matched by hash. Configuration is recorded by name, never by value. |
| Supply chain | Registry overrides, unpinned or git dependencies, known-vulnerable packages | Scanned and reported. Vulnerabilities are only "confirmed" when a real audit tool (npm audit, pip-audit, osv-scanner) reports them, run with approval; everything else is labelled unverified. |
| Escaping the source folder | Symbolic links pointing at `/etc` or the user's home folder, a file swapped for a link while it is scanned, named pipes that block a reader, file names that spoof the report | Links are never followed; on Linux and macOS the walk uses directory descriptors and `O_NOFOLLOW`, so a swap mid-scan is not followed either. Pipes, sockets and devices are never opened. Odd names are shown escaped. Anything not scanned is reported. |
| Destructive changes | Migrations, deletes, overwrites, force pushes | Need explicit approval; migrations carry a data-loss risk rating and a plan with backup, dry run and rollback. Sources are never modified. |
| Fabricated results | A report that claims tests passed, or claims a website or a closed backend was studied, without it happening | Test results count only with evidence written by `run_tests.py` and checked by `verify_tests.py`: a verdict for every run, a hash-chained ledger, a fingerprint of the tested code, read-only files, optional HMAC signing and an external copy. Evidence from an input the session had no capability to read is rejected; a closed source cannot cite code or claim an observed backend. |
| Unauthorised access | Logging into other people's accounts, getting past paywalls, scraping | Closed products are studied through public material and the user's own account only, at normal speed with the user present. |
| Licence violations | Copying code the licence does not allow | `reuse` and `adapt` are refused for sources whose `code_reuse` is not `allowed`; closed sources are always rebuilt. |

## What the checks cannot do

- **Approvals are tamper-evident, not proof of consent (3.3.1).** Every
  approval `approvals.py` writes is signed (HMAC-SHA256) with a key kept in
  a keystore outside the workspace: `$FEATURE_MIXER_KEYSTORE`, or
  `~/.config/feature-mixer/`. On Linux and macOS the keystore folder is
  `0700` and its files `0600`, owned by you; a keystore that is a link, is
  owned by someone else, is readable by group or others, has a hard-linked
  key, or sits inside the project folder is refused, and so is everything
  that needs it. The signature covers the action, the scope (folder, runner,
  command hash, code fingerprint, results file), the plan fingerprint,
  expiry, use limit, who and when, the consent mode, a random nonce, the
  project id and the project folder's path. Use counts and revocations are
  kept in the keystore, not in `mixer/approval-log.jsonl`, which is now an
  audit trail only. So an approval edited by hand, an approved command
  swapped afterwards, an approval copied to another project or folder, a
  single-use approval replayed after the log is deleted, or a revocation
  removed from `project.json` is refused. Records without a signature
  (3.3.0 and earlier) are refused with a request to grant them again.
  `python3 feature-mixer/scripts/keystore.py --project <project folder>`
  shows where the keystore is and whether it is usable (read-only).
  - **What a signature does not show:** that a human agreed. It shows the
    record was written by `approvals.py` with access to your keystore and
    has not changed since. Any program running as your OS user, the agent
    included, can read the key or run `approvals.py` (test code run in the
    sandbox cannot since 3.4.0; under an `isolation: none` approval it
    can), so the keystore protects against things that can
    write the workspace but not your home folder (a collaborator's commit,
    a synced or copied folder, a source repository, a sandboxed tool), not
    against your own account. Each record says how consent was taken:
    `agent-recorded` (Claude relayed a yes you gave in chat;
    `--user-confirmed`) or `terminal-confirmed` (someone typed `yes` at the
    terminal prompt; `--confirm-on-terminal`). The second is stronger only
    if no agent drives that terminal. That a human said yes still rests on
    Claude following the rule to grant only after a clear yes.
  - Phase approvals (`approve-phase`) and hand-written records for actions
    no script runs (migration, deployment) are not signed: they are
    fingerprints of what was approved, checked by `validate_project.py`,
    and no script runs anything on their strength.
  - Windows: the keystore folder's ACL is replaced with a single entry for
    the current user (`icacls`), and the keystore is refused if that fails.
    This path has not been run on Windows yet, and the ACL is not re-read
    on later opens.
- **Fingerprints detect change; they do not prove authenticity.** Editing
  one evidence file is caught. Rewriting the files, `run.json`, the report
  and the whole ledger consistently is not caught, unless the runs were
  signed with an `--evidence-key` the forger could not read, or compared
  with an `--evidence-copy` kept out of its reach. Tests run in the same
  process as the code under test, so that code could tamper with its own
  results. `verify_tests.py --rerun`, in isolation and with approval, is
  the real proof.
- **Process termination has gaps.** A process that leaves the test's process
  group (for example with `setsid`) is not killed; it is reported when it
  keeps the output open. On Windows, children are stopped with
  `taskkill /T`, which reaches only processes still linked to the test; a
  job object would be stronger and is not implemented.
- Secret and injection scanning uses patterns. Known false negatives: secrets
  split across string formatting (`"%s%s" % (a, b)`) or built at run time,
  encodings other than base64 (hex, rot13, compression), instructions in
  images or other languages, and instructions phrased as ordinary prose.
  Known false positives: discussions of prompts in AI-related code,
  documentation examples, test fixtures, and random-looking identifiers
  (reported as low-severity `possible-secret`). Treat a clean scan as
  "nothing obvious", not as "safe".
- Import maps and dependency necessity are static analysis: evidence, not
  certainty. Packages loaded by plugins, configuration or computed names are
  not seen, so "possibly unused" is only said with full import coverage.
- **The sandbox (3.4.0) is Linux only and has known gaps.** It needs
  Landlock ABI 3 or later (Linux 6.2+) and user namespaces (Ubuntu 24.04
  restricts them through AppArmor by default:
  `kernel.apparmor_restrict_unprivileged_userns=0`).
  `python3 feature-mixer/scripts/sandbox.py --check` says whether it works
  here. Tested on Linux 6.18 (Landlock ABI 7) as root and as an
  unprivileged user; macOS and Windows have no sandbox, so there nothing
  runs unless the user approves `isolation: none`, which gives the command
  the user's full access and is recorded in `run.json`. Not covered: no PID
  namespace, so world-readable `/proc` entries of other processes (command
  lines) can be read and a process that leaves the test's process group
  outlives the run (still sandboxed, and it can keep writing in the app
  folder); on Landlock ABI below 6 a test can signal the user's other
  processes; no CPU, memory or disk limits beyond the timeout and the log
  cap; the kernel itself is trusted (a kernel exploit escapes any of this).
  The app folder is writable by design, so a test can still change the
  code it tests; the code fingerprints taken before and after the run show
  it. For untrusted source code, a disposable VM is still the stronger
  choice.
- Nothing here is a security review of the app Feature Mixer builds. Have the
  result reviewed before it handles real users or real data.

## Reporting a vulnerability in Feature Mixer

If you find a way to make Feature Mixer leak secrets, run code without
approval, follow instructions from a source, or report results that did not
happen, please open an issue at
[github.com/guy34/feature-mixer-skill/issues](https://github.com/guy34/feature-mixer-skill/issues)
with the steps to reproduce. If the details are sensitive, open an issue
asking for a private contact instead of posting them.
