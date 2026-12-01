# Limitations and unimplemented features

## 3.7.1 additions (artifact ownership)

- **Provenance starts when a step completes with 3.7.1.** Steps completed earlier have no record per artifact, so
  their artifacts are judged by the step's state as in 3.7.0 (a hand edit of a classification column is not seen
  until the classification has completed once with 3.7.1). The step-level output fingerprints that older versions
  recorded are not used for this: the shipped demo already differs from them in two steps, because the
  fingerprints were defined differently when it was recorded.
- **A run begun with 3.7.0 and completed with 3.7.1 is checked whole file by whole file**, as 3.7.0 did: what
  changed in a file it fingerprinted whole cannot be told apart.
- **Writers are the documented ones only.** A fix that the security audit needs is made by reopening the build
  (code-implementation), not inside the audit run: the audit is not a writer of the change plans.
- **The notes column of the menu is no one's**: it is never checked.
- **A classification may add rows with picks already in them** (a menu rebuilt with its picks): new rows are its
  own; only a changed pick of a row that stays is the selection's.

## 3.7 additions (independent capability execution)

- **Areas are found by words.** "Analyze the X" is a comparison of X when X is an area the router knows or a
  leftover content word ("frontend" reads as "ui"); when no source has anything on X, the comparison says so and
  lists the areas that exist. It is not a code-level analysis of a layer.
- **The output guard covers the artifact registry's files only**, not the target app (patches.py and its unit scope
  cover that) and not project.json. Since 3.7.1 it compares parts of shared files and records the documented
  co-writes (see 3.7.1 below).
- **Cancel cannot undo writes.** It restores a step's record when nothing it produced changed; files a run changed
  stay as they are and are named. A run begun with an older version (no baseline) is recorded as cancelled.
- **Prerequisites are never run by `ask`.** `may_start` says Claude may do them; Claude does them through their own
  begin/complete. Reconnaissance and the security audit may stop midway for an approval or decision.
- **History is the event log.** `fm-log.jsonl` is append-only; a workspace copied without it has no history.
- **"Both" is resolved against the last two areas only**, and only when the earlier messages are passed with
  `--previous`.

## 3.6.1 additions (deduplication)

- **Subjects are found by words.** The subject is the phrase after "for", "of", "about", "on" or "in", up to five
  words, minus the app itself and pronouns. A subject named another way ("the fitness one", "Product A's cost")
  is not seen, and then the two tasks are compared by their details: equal details merge, extra details ask.
- **Synonyms follow the router's topic table.** Two comparisons the router reads as one topic ("their sessions",
  "their authentication": both authentication) are one comparison, because they run the same command.
- **"Similar" asks, it does not decide.** Both tasks stay ready; if the user does not answer, both are done.
- **Repeat words are a fixed list** ("again", "once more", "rerun", "redo", "refresh", "latest data", "up to
  date", "outdated", "from scratch"). A repeat said another way ("one more pass") is read as a duplicate and not
  run again.
- A second roadmap or estimate phrased without a verb ("a roadmap for the mobile app and one for the web app")
  is one part, so one task (the 3.6 splitting rule).

## 3.6 additions (compound requests)

- **Splitting is by words, not understanding.** A message is split before action verbs, at "then", "after
  that", ";", sentences and "but". A task phrased without a verb ("the conflicts and the architecture, please") stays
  one part; an object list with a verb inside it ("compare login and test coverage") can be split wrongly. The
  20 scenarios and 12 held-out phrasings pass (the held-out set was measured once at 11 of 12, then one general
  cause was fixed); that is not a measured accuracy on real conversations.
- **Conversation tasks are not executed by Feature Mixer.** Competitor research, roadmaps, recommendations,
  estimates, weaknesses outside the security audit and suggested improvements are answered by Claude in its reply.
  Feature Mixer only orders them and says what they rest on; it cannot check the answer or know whether a past
  reply gave one (`earlier` means "asked in an earlier message", not "answered").
- **Follow-ups need the earlier messages.** Claude must pass them with `--previous` (oldest first). Without them a
  follow-up is read on its own. A follow-up that names no earlier task ("drop that") removes nothing and is read on
  its own; a correction without a named task replaces the last one.
- **Dependencies are of three kinds only**: the registry's hard dependencies between capability tasks that produce
  something, a fixed table of what conversation tasks build on, and explicit words ("then", "based on those"). A
  dependency the user implies in another way is not seen.
- **Conflicts detected**: the same feature kept and dropped, two different choices for one area, a task the same
  message excludes, a writing task under "do not modify any files". Other contradictions (two incompatible
  stacks named in different words) are not detected.
- **`--run` runs read-only tasks only**, one after another in dependency order; "can go together" means no task
  needs the other, not that they run in parallel processes.
- **"Improve this project"** offers options from the workspace (failed or stale steps, unresolved conflicts, unbuilt
  units, critical findings) plus two general ones; it does not rank them.
- A topic word left over from the verb can show in a task's label ("Show the results of \"design the combined
  app\" (about review)"); this is the 3.5.1 topic extraction, unchanged.

## 3.5.2 additions (approval binding)

- **A request records what was shown, not that it was seen.** `approvals.py request` is run by Claude when it
  presents an operation; nothing proves the user read it. The binding guarantees that a yes can only approve a
  recorded, pending, unchanged request that matches the user's words, not that the user understood it.
- **Consent is still relayed.** As before, `--user-confirmed` rests on Claude recording a yes only after the user
  gave it, and anything running as the user can run `approvals.py` or read the keystore key
  (`engines/security.md` section 5). Requests are signed with the same key, so they stop edits by something that
  can write the workspace but not the home folder; they do not stop the agent itself.
- **Change detection covers what has a fingerprint.** A plan request goes stale when the plan changes, a phase
  request when its decision files change, a patch request when the patch changes, a test request made with
  `--bind-code` when the code changes. A command request without `--bind-code` binds the exact command, folder,
  isolation, network, expiry and uses, but not the files the command reads.
- **Request lifecycle is as trustworthy as the keystore (3.5.3).** Whether a request is pending, recorded,
  rejected or superseded is kept in the keystore, outside the workspace (3.5.2 kept it in an unsigned `status` field,
  which could be edited to reopen a rejected request; fixed). Anything that can write the keystore folder (the same
  OS user, including the agent) can still change it, exactly as it can reset use counts or revocations. Deleting the
  keystore's state file makes every pending request `unverifiable` (refused), but it also forgets use counts and
  revocations, as before. A clock moved backwards extends validity.
- **3.5.2 requests that were never answered need presenting again**: they have no lifecycle record and are refused.
- Phase approvals (`phases.<phase>`) are unsigned records, as before 3.5.2. A request's `recorded` state is kept in
  the keystore, but the phase approval itself is still checked only by its fingerprint.
- **`--presented` with a step name** means that step's latest request; two requests for one plan or phase cannot
  both be pending (the newer supersedes the older), but several action requests can, and then only the id decides.
- **Grants without `--request` still work** (backward compatibility). Only `fm.py ask` insists on a request; a
  direct `approvals.py grant` with a scope behaves as in 3.5.1.

## 3.5 additions

- **The router is deterministic pattern matching, not language understanding.** 3.5.1 reads 161 scenario
  phrasings correctly (tests/test_routing_matrix.py) and the 36 of 3.5.0, but those include the phrasings it was
  tuned on. On phrasings written after tuning and measured once, it read 17 of 30, 20 of 30 and 13 of 20
  correctly (about 60 to 67 %); most misses came back `unclear` (it asks), and 6 of the 80 would have planned the
  wrong work (all fixed afterwards, so those sets are no longer unseen). Expect roughly one message in three
  phrased in an unusual way to be asked about or misread. The plan, not the router, decides prerequisites and
  approvals, so a misreading cannot skip a gate; at worst it plans the wrong (still gated) work, which Claude
  shows before doing it.
- **Context is only what Claude passes.** Follow-ups and corrections are read against `--previous` (one message);
  a yes approves only `--presented`. The router keeps no conversation history of its own, so a follow-up two
  messages back, or a yes when Claude did not pass what it presented, comes back as a question.
- **Known misreadings** (measured, not fixed, to keep the last set honest): "what do the two apps have in
  common?" shows the features instead of comparing; "swap Express for FastAPI" ("for" instead of "with"/"to") and
  "I'm not convinced we need the labels" are not read as changes; "what would change if we used MySQL?" shows the
  design instead of the impact; "remind me which database we picked" shows the selection; "restart from the
  selection" is unclear.
- **Negation is clause-based.** A clause starting with "don't", "without", "not yet", "skip the <step>", "hold off
  on" is removed; negation inside a clause ("build everything except the comments") is not understood and is
  read as the positive request (the plan still shows what would run before anything does).
- **Topics resolve by words.** "The dashboard" finds features, unified features, units, conflicts and decisions
  whose names or descriptions contain the topic or its synonyms (a fixed table for authentication, database, API,
  deployment and a few more). A feature named differently ("workload overview") is not found; Claude asks which
  unit is meant when nothing matches.
- **Change impact is a search, not a proof.** It lists decisions, stack entries, configuration, units and change
  plans that mention the old choice or belong to its area (for a database, files that look like database files).
  Something affected but named otherwise is not listed. Recording the change still makes every finished step
  from the changed one on stale, so nothing downstream counts until it is redone, whatever the search found.
- **Parts of a step reopen the whole step's validation.** Reclassifying the menu or settling one conflict
  re-runs that step's checks and, for compatibility, needs its approval again; later steps go stale if the
  outputs changed. There is no finer-grained approval.
- **A scoped build keeps the build step open.** "Implement the dashboard" builds its units, but security audit,
  verification and the final report wait until every unit of the plan is built, as in 3.4.
- **Comparisons are as good as the source reports.** They compare what reconnaissance and extraction recorded
  (features, the report's auth / stack / data sections, code_intel facts); they do not read source code again.
- **3.4 does not see change records.** Close or cancel open changes before going back to 3.4.

## 3.3 additions

- The router reads a short command name that is also an everyday word ("build", "plan", "test") as a task when a
  sentence follows it. It is a heuristic; `fm.py route` shows its reading, and Claude asks when it disagrees
  with what the user plainly meant.
- `fm.py` records what each step was built on as fingerprints of the workspace files. A change made outside
  those files (for example a source edited after reconnaissance without re-running the scan) is not seen until
  the tools are run again.
- The ten step reports are written by code inside `fm.py`, not from template files, so restyling them means
  editing Python. Their content comes only from the workspace files.
- The approval for the implementation plan, like every approval, is a record in the workspace, signed (3.3.1)
  with a key kept outside it: the scripts check that the record was written by `approvals.py` and not changed
  since, and that what is built matches what it names, not that a person typed the yes.
- The CI workflow has not run on GitHub yet, so Windows and macOS results are unknown. The Go and Java
  end-to-end runs were not done.
- `source fetch` (a real clone) is covered by tests of its refusal and its command only; no clone ran in the
  3.3 runs.

## 3.2 additions

- **Migration plans are verified on generated rows**, not on your data: twelve rows with ordinary values,
  NULLs, every enum value and one edge case. The SQL is SQLite; for PostgreSQL or MySQL the plan is the
  template for the steps. `down` restores from the copy `up` keeps, so it refuses once rows were added or
  removed after `up`; it does not reconstruct rows written later. Self-referencing keys that change type are
  left as an open decision.
- **Generated tests are characterization tests.** They check that routes keep their method and login
  boundary as code_intel read them; they do not test what a feature does, and they inherit any route or auth
  code_intel got wrong (regenerate after an intended change). A route that starts failing validation (422) is
  not an auth change and is not flagged. In http mode a 404 on a path with parameters is skipped.
- **repro.py checks determinism, not correctness**: an analysis that is wrong the same way every time
  reproduces. It runs only the local analysis scripts. A workspace input counts every report in the workspace
  (except logs, checkpoints, test runs, the manifest and the entry's own outputs), so later reports make
  earlier `--mixer` entries input-changed even when they did not read them.
- **One end-to-end run** (two Flask apps, `benchmarks/e2e`), done by the tool's author with approvals given by
  the operator. Other stacks are covered only by the per-tool benchmarks.
- **Model extraction conventions are listed**, now including Django (bases in other files, abstract models,
  AbstractBaseUser / PermissionsMixin / AbstractUser fields, `<app>_<model>` tables from the folder name;
  `AppConfig.label` overrides are not read), GORM, Flask-SQLAlchemy and SQLAlchemy 2 `Mapped[...]`.
- `verify_build.py` looks for documented environment variables only in `.env.example` files.
- **Isolated mode.** The 3.0 and 3.2 scripts put their own folder on `sys.path`; eleven 2.2 scripts
  (`validate_project.py`, `approvals.py`, `run_tests.py`, `check_compatibility.py` and others) rely on Python
  adding it, so `python3 -I scripts/<name>.py` fails with ModuleNotFoundError. Run them without `-I`.

## 3.0 additions

- **Lexical, not semantic, for JS/TS, Go, Java/Kotlin.** Routes, models and
  symbols are read from tokens and patterns. Computed paths, routers built in
  loops, decorators applied indirectly and framework conventions not listed
  are missed. Every fact says how it was read. Ruby, PHP, C#, Rust, Swift,
  Scala, Elixir and Dart code is listed as not analysed (Rust imports only).
- **Non-literal route prefixes** (for example `settings.API_V1_STR`) are
  resolved only from a literal default in a settings class, and then labelled
  as overridable by the environment; anything else stays `unresolved_prefix`.
- **Framework conventions are listed, not open-ended.** Django REST framework
  routers and generic views, Gin groups passed to functions, NestJS global
  prefixes and middleware consumers, Spring Security matcher rules are read
  (3.1); custom routers, `@action` extra routes, Spring's lambda DSL beyond
  `requestMatchers`, and middleware chosen at run time are not.
- **Auth per route is detected, not proven**: decorators, dependencies,
  middleware names, functions whose body refuses (401/403, redirect to login)
  and app-wide hooks. A check performed elsewhere (gateway, proxy) is invisible.
- **Security audit is pattern- and ast-based.** Taint is followed within one
  function in Python; JS is line/token based; minified and vendored bundles
  are skipped. "Confirmed" means the weak construct is present, not that it is
  exploitable. Known vulnerabilities in dependencies come only from audit
  tools the user runs.
- **Compatibility verdicts rest on extracted facts.** Performance findings are
  heuristics; the risk score is a documented formula, not a probability.
  Semantic equivalence of two entities is still a user decision.
- **Scale.** On 32,002 files (the Python 3.13 installation) a cold
  `code_intel.py` scan took 121 s and about 590 MB of memory and wrote a
  136 MB intel.json (3.2; 3.1: 125 s, 583 MB); a cached re-scan took 12.4 s.
  Very large monorepos should be scanned per package.
- **Benchmarks are self-authored**; the real-repository check uses 10 public
  repositories (11 targets) at pinned commits. Every one of them has now been
  used to fix defects, so its 202/202 is not a held-out score; the held-out
  first runs scored 34 of 148 exact paths (see docs/ENGINEERING-REPORT-3.0.md).
- **Auth per route is scored as required vs not**; "optional" is reported but
  the real-repository check does not grade it separately.
- **Not implemented:** behaviour-level test generation (3.2 generates route and
  auth-boundary tests only), migration execution against real data, visual
  comparison, TypeScript compiler-based parsing, semgrep rules shipped with the skill.


What Feature Mixer 2.2 does not do, or does only approximately. Read this
before relying on it for real work. Each item says whether 2.2 changed it.

## Approvals and evidence

- **An approval record is not proof that a human agreed.** `run_tests.py`
  enforces that what runs is exactly what an approval names, within its
  expiry and use limit, and logs every attempt. Since 3.3.1 the record is
  signed with a key in a keystore outside the workspace, and use counts and
  revocations live there too, so editing, copying or replaying a record, or
  deleting the log, is refused. But the key is readable by every program
  running as your OS user, so an agent that ignores the rules (or test code
  an approval let run) could still read it and sign a record itself. The
  record says whether consent was `terminal-confirmed` or `agent-recorded`;
  neither proves a person. (2.2: enforced scope and logging; 3.3.1:
  tamper-evident records; the consent itself is still a rule.)
- **The keystore is checked on POSIX only.** Folder `0700`, files `0600`,
  owner, links and hard links are checked on every open on Linux (tested)
  and macOS (same code, not run). On Windows the ACL is set once with
  `icacls` and not re-read; the Windows path has not been run.
- **Moving a project invalidates its approvals.** They are bound to the
  folder's path; grant them again after a move or a copy.
- **Fingerprints are not authenticity.** The ledger, the report's
  fingerprint of `run.json` and the code fingerprint catch edits, reuse and
  stale evidence. A consistent rewrite of everything (files, record,
  report, whole ledger) is undetectable without an `--evidence-key` the
  writer could not read or an `--evidence-copy` out of its reach. A test
  asserts this limit, so it cannot silently change. `--rerun` (with
  approval) is the real proof, and it re-runs only unittest-harness runs
  automatically.
- **Tests run with the code under test.** A test can tamper with the
  harness's results in its own process. Isolation and a rerun are the answer.
  Since 3.4.0 the test runs in `sandbox.py`'s sandbox, so it can no longer
  reach `mixer/`, the keystore or anything outside the app folder, but the
  results it writes in its own private folder are still its own.
- **The sandbox is Linux only (3.4.0).** It needs Landlock ABI 3+ (Linux
  6.2+) and user namespaces; on macOS, Windows and older or restricted Linux
  nothing runs unless the approval says `isolation: none` (full access,
  recorded in `run.json`). Tested on Linux only. No PID namespace (other
  processes' world-readable `/proc` entries are visible; a process that
  leaves the test's group outlives the run, still sandboxed); no signal
  scoping below Landlock ABI 6; no CPU, memory or disk limits. Tools that
  need folders outside the allow-list (editable installs elsewhere,
  `PYTHONPATH`, a module cache in the home folder) fail inside it; there is
  no option to widen the allow-list yet.
- **Process termination.** Processes that leave the test's process group
  (`setsid`) are not killed (in the sandbox they die when the runner dies,
  through `PR_SET_PDEATHSIG`, but not at the end of a normal run). On Windows, `taskkill /T` reaches only processes
  still linked to the test; job objects are not used.
- **The scripts cannot read code.** They check that claims are structured,
  linked and consistent, not that Claude understood a feature correctly.
- **Capability records are self-reported for Claude's own tools.**

## Security scanning

- **Pattern-based.** Known false negatives: secrets assembled with string
  formatting or at run time, encodings other than base64, instructions in
  images or other languages, instructions phrased as ordinary prose. Known
  false positives: prompt discussion in AI-related code, documentation
  examples, test fixtures, random-looking identifiers (low-severity
  `possible-secret`). On the Python standard library (27,847 files) it
  reported 6 instruction-text, 3 secret and 68 low-severity possible-secret
  findings, all false positives or documentation examples. (2.2: many more
  variants detected, instruction false positives down from 35.)
- **Descriptor-safe walking is POSIX only.** On Windows the scanner and
  indexer use `os.walk` with link checks; a file swapped for a link between
  the check and the open is not caught there. Tested for parity on Linux,
  not run on Windows.
- **"Scan before reading" is an instruction, not a lock.**
- **A sandbox for test commands only** (3.4.0, Linux): sources are still
  read, not run, and nothing reviews the security of the built app.

## Analysis

- **Static import analysis is evidence.** Python is parsed with `ast`; JS/TS,
  Go, Rust and Java are read by pattern; other languages are listed as not
  supported. Plugins, configuration-loaded packages and computed imports
  are not seen; "possibly unused" is said only with full coverage. (2.2:
  `ast`, aliases, workspaces, dynamic imports, coverage.)
- **Version ranges** are exact for npm, Cargo, Poetry and PEP 440 release
  versions. Pre-releases are read as their release version, environment
  markers are not evaluated, and `!=` excludes only exact versions. Each of
  these is reported as uncertain. Go modules use minimal version selection
  and are not range-checked. (2.2: replaces the major-version heuristic.)
- **Meaning needs facts.** The checker compares descriptions, enums, units,
  delete policies and relations only when the source reports record them.
  Descriptions are compared by shared words, which is crude. Synonym prompts
  come from a fixed list and field overlap. A decision is always the user's.
- **Vulnerabilities need a tool run** (npm audit, pip-audit, osv-scanner).
- **Closed products**: their backend is documented or inferred, never
  observed (2.2: enforced).

## Building and testing

- **The build is Claude's work.** Quality depends on the model and the size
  of the job.
- **Instruction-only rules.** Changing requirements, long sessions,
  half-applied migrations, proprietary services and API response samples
  are handled by instructions that the scripts cannot fully enforce
  (`docs/WORKFLOW-REVIEW.md` marks which).
- **Browser end-to-end tests** run only where a browser driver can be
  installed (with approval); otherwise journeys are tested over HTTP.
- **Real integrations** are not testable unless the user connects them.

## Not implemented

- Automatic re-run of non-unittest test runs inside `verify_tests.py`.
- Job objects on Windows; cgroup-based process containment on Linux.
- Signatures that prove who granted an approval: 3.3.1 signs approvals,
  but with a key any process running as the user can read. A key only the
  user can unlock (a passphrase, a hardware key, an OS keychain prompt) is
  not implemented.
- Signed phase approvals (`approve-phase`); they are fingerprinted, not
  signed.
- Screenshot or visual comparison between source screens and the new app.
- Automatic creation of containers or virtual machines; deployment automation.

## Benchmarks

- **Small, fictional scenarios.** 16 scenarios, up to about 1,100 files. They
  test the workflow and its honesty, not real-world scale or messiness.
- **Keyword matching** in `score.py` can miss a correct answer worded
  differently, or credit a wrong one that uses the right words.
- **Same author.** The answer keys, the hidden tests, the reference and
  naive builds and the skill were written by the same author. The hidden
  tests are shown to discriminate (they pass on a correct build and fail on a
  naive one), and runs never see keys or hidden tests. That shows the tests
  can tell a good build from a bad one; it does not make them independent.
- **Few runs.** See `benchmarks/RESULTS.md` for how many runs each number
  rests on. Model output varies.
- **Windows was not tested.**
