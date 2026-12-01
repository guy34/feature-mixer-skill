# TagNotes: the commands of the 3.3 demo run

Written by `operator/run.py`. `$FM` is `feature-mixer/scripts`. Each block is one command and the first lines it printed.

## setup

The user asked for one notes app with labels, from their two tools. Their words: "/feature-mixer mix jotter and labeller into one notes app with labels".

```console
$ python3 $FM/fm.py route -- '/feature-mixer mix jotter and labeller into one notes app with labels'
{"command": "task", "args": "mix jotter and labeller into one notes app with labels"}
[exit 0]
```

```console
$ python3 $FM/fm.py init --name TagNotes --target app
TagNotes (FM-b6cfaf5c73): mode full, selection manual, target app
[exit 0]
```

```console
$ python3 $FM/fm.py source add sources/jotter --name Jotter --access own-code
added A Jotter (local-directory)
[exit 0]
```

```console
$ python3 $FM/fm.py source add sources/labeller --name Labeller --access own-code
added B Labeller (local-directory)
[exit 0]
```

Adding the same folder again is refused:

```console
$ python3 $FM/fm.py source add ./sources/jotter/
refused: already added as A (Jotter): ./sources/jotter/. Nothing changed; `fm.py source list` shows every source
[exit 2]
```

```console
$ python3 $FM/fm.py status
TagNotes (FM-b6cfaf5c73), 2 source(s)
  reconnaissance           pending                
  feature-extraction       blocked                needs reconnaissance
  feature-selection        blocked                needs reconnaissance
  compatibility-analysis   blocked                needs reconnaissance
  architecture-design      blocked                needs reconnaissance
... (6 more lines)
[exit 0]
```

## reconnaissance

```console
$ python3 $FM/fm.py begin reconnaissance
reconnaissance: started. Follow engines/reconnaissance.md; then run `fm.py complete reconnaissance`
[exit 0]
```

```console
$ python3 $FM/check_environment.py --mixer mixer/ --target app
terminal             available     check_environment.py ran in a shell
test_execution       available     can run tests with: python, pytest, node
isolation            available     containers possible with docker
vulnerability_audit  partial       audit tools present: npm (they need network; run only with approval)
filesystem_write     available     can write in .
network              not-checked   scripts never touch the network; Claude records this if it matters
... (5 more lines)
[exit 0]
```

```console
$ python3 $FM/check_environment.py --mixer mixer/ --set browser=not-needed 'both sources are local folders of the user'"'"'s own code'
terminal             available     check_environment.py ran in a shell
test_execution       available     can run tests with: python, pytest, node
isolation            available     containers possible with docker
vulnerability_audit  partial       audit tools present: npm (they need network; run only with approval)
filesystem_write     available     can write in .
network              not-checked   scripts never touch the network; Claude records this if it matters
... (5 more lines)
[exit 0]
```

```console
$ python3 $FM/check_environment.py --mixer mixer/ --set web_fetch=not-needed 'both sources are local folders of the user'"'"'s own code'
terminal             available     check_environment.py ran in a shell
test_execution       available     can run tests with: python, pytest, node
isolation            available     containers possible with docker
vulnerability_audit  partial       audit tools present: npm (they need network; run only with approval)
filesystem_write     available     can write in .
network              not-checked   scripts never touch the network; Claude records this if it matters
... (5 more lines)
[exit 0]
```

```console
$ python3 $FM/check_environment.py --mixer mixer/ --set repository_access=not-needed 'both sources are local folders of the user'"'"'s own code'
terminal             available     check_environment.py ran in a shell
test_execution       available     can run tests with: python, pytest, node
isolation            available     containers possible with docker
vulnerability_audit  partial       audit tools present: npm (they need network; run only with approval)
filesystem_write     available     can write in .
network              not-checked   scripts never touch the network; Claude records this if it matters
... (5 more lines)
[exit 0]
```

```console
$ python3 $FM/check_environment.py --mixer mixer/ --set external_api=not-needed 'both sources are local folders of the user'"'"'s own code'
terminal             available     check_environment.py ran in a shell
test_execution       available     can run tests with: python, pytest, node
isolation            available     containers possible with docker
vulnerability_audit  partial       audit tools present: npm (they need network; run only with approval)
filesystem_write     available     can write in .
network              not-checked   scripts never touch the network; Claude records this if it matters
... (4 more lines)
[exit 0]
```

```console
$ python3 $FM/scan_source.py sources/jotter --out mixer/sources/A-jotter/security-scan.json
scanned 8 file(s); findings: execution-hook 1
[exit 0]
```

```console
$ python3 $FM/index_repo.py sources/jotter --out mixer/sources/A-jotter/index.json
indexed 8 files, 121 lines, 2 modules -> mixer/sources/A-jotter/index.json
[exit 0]
```

```console
$ python3 $FM/code_intel.py scan sources/jotter --out mixer/sources/A-jotter/intel.json --md mixer/sources/A-jotter/intel.md --app A
8 files, 9 symbols, 0 routes, 1 entities, 1 frameworks -> mixer/sources/A-jotter/intel.json
[exit 0]
```

```console
$ python3 $FM/security_audit.py sources/jotter --intel mixer/sources/A-jotter/intel.json --out mixer/sources/A-jotter/security-audit.json --md mixer/sources/A-jotter/security-audit.md
confirmed: 0 (none); potential: 0
[exit 0]
```

```console
$ python3 $FM/scan_source.py sources/labeller --out mixer/sources/B-labeller/security-scan.json
scanned 8 file(s); findings: execution-hook 1
[exit 0]
```

```console
$ python3 $FM/index_repo.py sources/labeller --out mixer/sources/B-labeller/index.json
indexed 8 files, 130 lines, 2 modules -> mixer/sources/B-labeller/index.json
[exit 0]
```

```console
$ python3 $FM/code_intel.py scan sources/labeller --out mixer/sources/B-labeller/intel.json --md mixer/sources/B-labeller/intel.md --app B
8 files, 11 symbols, 0 routes, 1 entities, 1 frameworks -> mixer/sources/B-labeller/intel.json
[exit 0]
```

```console
$ python3 $FM/security_audit.py sources/labeller --intel mixer/sources/B-labeller/intel.json --out mixer/sources/B-labeller/security-audit.json --md mixer/sources/B-labeller/security-audit.md
confirmed: 0 (none); potential: 0
[exit 0]
```

```console
$ python3 $FM/code_intel.py compare A=mixer/sources/A-jotter/intel.json B=mixer/sources/B-labeller/intel.json --out mixer/compat/cross-intel.json --md mixer/compat/cross-intel.md
0 shared endpoint(s), 0 shared entit(ies), 0 cross-source duplicate(s), 0 architecture difference(s) -> mixer/compat/cross-intel.json
[exit 0]
```

```console
$ python3 $FM/dep_graph.py --mixer mixer/ --out mixer/compat/dep-graph.json --md mixer/compat/dep-graph.md --mermaid mixer/compat/dep-graph.mmd
4 nodes, 4 edges, 1 shared package(s), 0 finding(s) (0 high or critical) -> mixer/compat/dep-graph.json
[exit 0]
```

Rights, read from each source's LICENSE file (MIT) and confirmed by the user as their own code:

```console
$ python3 $FM/fm.py source set A --licence MIT --code-reuse allowed --slice 'notes: add, list, delete'
A Jotter: access own-code, licence MIT, code reuse allowed, slice: notes: add, list, delete
[exit 0]
```

```console
$ python3 $FM/fm.py source set B --licence MIT --code-reuse allowed --slice 'labels: add, remove, find, counts'
B Labeller: access own-code, licence MIT, code reuse allowed, slice: labels: add, remove, find, counts
[exit 0]
```

Feature ids come from the registry, never typed by hand:

```console
$ python3 $FM/fm.py ids new A 'Add a note'
A-F001
[exit 0]
```

```console
$ python3 $FM/fm.py ids new A 'List notes'
A-F002
[exit 0]
```

```console
$ python3 $FM/fm.py ids new A 'Delete a note'
A-F003
[exit 0]
```

```console
$ python3 $FM/fm.py ids new B 'Label an item'
B-F001
[exit 0]
```

```console
$ python3 $FM/fm.py ids new B 'Remove a label'
B-F002
[exit 0]
```

```console
$ python3 $FM/fm.py ids new B 'Find items by label'
B-F003
[exit 0]
```

```console
$ python3 $FM/fm.py ids new B 'Label counts'
B-F004
[exit 0]
```

```console
$ python3 $FM/checkpoint.py mixer/ --phase recon
CP1 for recon: snapshot:checkpoints/CP1
[exit 0]
```

```console
$ python3 $FM/fm.py complete reconnaissance
reconnaissance: done; report mixer/reconnaissance.md
TagNotes (FM-b6cfaf5c73), 2 source(s)
  reconnaissance           done                   
  feature-extraction       pending                
  feature-selection        blocked                needs feature-extraction
  compatibility-analysis   blocked                needs feature-extraction
  architecture-design      blocked                needs feature-extraction
  implementation-plan      blocked                needs feature-extraction
  implementation           blocked                needs feature-extraction
  security-audit           blocked                needs feature-extraction
  verification             blocked                needs feature-extraction
  final-report             blocked                needs feature-extraction
next: /feature-mixer feature-extraction
[exit 0]
```

## feature-extraction

```console
$ python3 $FM/fm.py begin feature-extraction
feature-extraction: started. Follow engines/feature-intelligence.md; then run `fm.py complete feature-extraction`
[exit 0]
```

```console
$ python3 $FM/validate_feature_menu.py mixer/feature-menu.csv
7 features: unpicked 7
nothing is marked keep yet
[exit 1]
```

```console
$ python3 $FM/fm.py ids sync
[exit 0]
```

```console
$ python3 $FM/fm.py ids list
A-F001 active   Add a note
A-F002 active   List notes
A-F003 active   Delete a note
B-F001 active   Label an item
B-F002 active   Remove a label
B-F003 active   Find items by label
B-F004 active   Label counts
[exit 0]
```

```console
$ python3 $FM/checkpoint.py mixer/ --phase extraction
CP2 for extraction: snapshot:checkpoints/CP2
[exit 0]
```

```console
$ python3 $FM/fm.py complete feature-extraction
feature-extraction: done; report mixer/feature-inventory.md
TagNotes (FM-b6cfaf5c73), 2 source(s)
  reconnaissance           done                   
  feature-extraction       done                   
... (9 more lines)
[exit 0]
```

## feature-selection

The user's choice, in their words: "keep all the notes features, labels and finding by label; removing labels only if labelling is in; counts can wait". It goes in as rules:

```console
$ python3 $FM/fm.py begin feature-selection
feature-selection: started. Follow engines/feature-intelligence.md (Phase 3: selection); then run `fm.py complete feature-selection`
[exit 0]
```

```console
$ python3 $FM/fm.py select --include A-F001,A-F002,A-F003,B-F001,B-F003 --defer B-F004 --if B-F002:B-F001 --note 'the user'"'"'s first choice'
  A-F001: included
  A-F002: included
  A-F003: included
  B-F001: included
  B-F002: included (condition met)
  B-F003: included
  B-F004: deferred
[exit 0]
```

Asked first to keep finding by label without labelling, the tool warns instead of adding it:

```console
$ python3 $FM/fm.py select --exclude B-F001 --note 'what-if, undone next'
  A-F001: included
  A-F002: included
  A-F003: included
  B-F001: excluded
  B-F002: excluded (condition not met)
  B-F003: included
  B-F004: deferred
warning: B-F003 (Find items by label) needs B-F001 (Label an item), which is excluded: it is not added; include it, drop B-F003, or record how B-F003 works without it
[exit 0]
```

```console
$ python3 $FM/fm.py select --include B-F001 --note 'back to the user'"'"'s choice'
  A-F001: included
  A-F002: included
  A-F003: included
  B-F001: included
  B-F002: included (condition met)
  B-F003: included
  B-F004: deferred
[exit 0]
```

```console
$ python3 $FM/validate_feature_menu.py mixer/feature-menu.csv --show --format md
### not grouped

| ID | Pick | Feature | Source | Description | Priority | Size | Needs | Conflicts | Merge type | Compatibility | Evidence | Strategy |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| M01 | keep | Add a note | A | Title required, body optional | must | S |  |  | unique | compatible | A-E01;A-E02 | adapt |
| M02 | keep | List notes | A | Newest first | must | S | M01 |  | unique | compatible | A-E03 | adapt |
| M03 | keep | Delete a note | A | By id; unknown id is an error | should | S | M01 |  | unique | compatible | A-E04 | adapt |
| M04 | keep | Label a note | B | Normalised labels, added once | must | S | M01 |  | unique | adaptable | B-E01;B-E02;B-E03 | rebuild |
| M05 | keep | Remove a label | B | Removing a missing label has no effect | should | S | M04 |  | unique | adaptable | B-E04 | rebuild |
| M06 | keep | Find notes by label | B | Notes carrying a label | must | S | M04;M02 |  | unique | adaptable | B-E05 | rebuild |
| M07 | later | Label counts | B | Most used labels first | could | S | M04 |  | unique | adaptable | B-E06 | rebuild |


7 features: keep 6, later 1
... (1 more lines)
[exit 0]
```

```console
$ python3 $FM/validate_artifacts.py mixer/
artifacts are valid
[exit 0]
```

The user approved the picks and the merge plan:

```console
$ python3 $FM/approvals.py approve-phase --mixer mixer/ --phase selection --granted-by 'demo operator (stands in for the user)' --user-confirmed
phase selection approved by demo operator (stands in for the user) (fingerprint f3140faa5aa8...)
[exit 0]
```

```console
$ python3 $FM/checkpoint.py mixer/ --phase selection
CP3 for selection: snapshot:checkpoints/CP3
[exit 0]
```

```console
$ python3 $FM/fm.py complete feature-selection
feature-selection: done; report mixer/selected-features.md
TagNotes (FM-b6cfaf5c73), 2 source(s)
  reconnaissance           done                   
  feature-extraction       done                   
... (9 more lines)
[exit 0]
```

## compatibility-analysis

```console
$ python3 $FM/fm.py begin compatibility-analysis
compatibility-analysis: started. Follow engines/compatibility-analysis.md; then run `fm.py complete compatibility-analysis`
[exit 0]
```

```console
$ python3 $FM/check_compatibility.py mixer/ --write
scope: kept features only; apps: A, B
conflicts: high 1
  [high] database:workflow:label-item (open)
wrote compat/compatibility-report.json and compat/compatibility-report.md
[exit 0]
```

```console
$ python3 $FM/compat_matrix.py --mixer mixer/ --write
verdict PARTIALLY_COMPATIBLE, risk 9.0 (low); api=not-applicable, data_structures=compatible, database=compatible, authentication=compatible, authorization=compatible, framework=co
[exit 0]
```

```console
$ python3 $FM/resolve_conflicts.py mixer/ --write
2 open conflict(s); not integrable: none
[exit 0]
```

Shown to the user: one conflict read from the code (confirmed), one from reasoning about the reports (hypothetical). Their decisions:

```console
$ python3 $FM/compat_matrix.py --mixer mixer/ --write
verdict COMPATIBLE, risk 0.0 (low); api=not-applicable, data_structures=compatible, database=compatible, authentication=compatible, authorization=compatible, framework=compatible, 
[exit 0]
```

```console
$ python3 $FM/approvals.py approve-phase --mixer mixer/ --phase compatibility --granted-by 'demo operator (stands in for the user)' --user-confirmed
phase compatibility approved by demo operator (stands in for the user) (fingerprint 9a1b2b71b8cb...)
[exit 0]
```

```console
$ python3 $FM/checkpoint.py mixer/ --phase compatibility
CP4 for compatibility: snapshot:checkpoints/CP4
[exit 0]
```

```console
$ python3 $FM/fm.py complete compatibility-analysis
compatibility-analysis: done; report mixer/compatibility-report.md
TagNotes (FM-b6cfaf5c73), 2 source(s)
  reconnaissance           done                   
  feature-extraction       done                   
... (9 more lines)
[exit 0]
```

## architecture-design

```console
$ python3 $FM/fm.py begin architecture-design
architecture-design: started. Follow engines/architecture-design.md; then run `fm.py complete architecture-design`
[exit 0]
```

```console
$ python3 $FM/validate_artifacts.py mixer/
artifacts are valid
[exit 0]
```

With the design written, the compatibility check sees the migration it implies (B's text item becomes an integer note id, which would lose B's existing labels if they were imported) and asks for the user's yes:

```console
$ python3 $FM/check_compatibility.py mixer/ --write
scope: kept features only; apps: A, B
conflicts: high 1
  [high] database:workflow:label-item (resolved)
destructive migrations awaiting approval: migration:label
wrote compat/compatibility-report.json and compat/compatibility-report.md
[exit 0]
```

```console
$ python3 $FM/check_compatibility.py mixer/ --write
scope: kept features only; apps: A, B
conflicts: high 1
  [high] database:workflow:label-item (resolved)
wrote compat/compatibility-report.json and compat/compatibility-report.md
[exit 0]
```

```console
$ python3 $FM/compat_matrix.py --mixer mixer/ --write
verdict COMPATIBLE, risk 0.0 (low); api=not-applicable, data_structures=compatible, database=compatible, authentication=compatible, authorization=compatible, framework=compatible, 
[exit 0]
```

The decision file changed, so the compatibility approval no longer matches it:

```console
$ python3 $FM/fm.py status
TagNotes (FM-b6cfaf5c73), 2 source(s)
  reconnaissance           done                   
  feature-extraction       done                   
  feature-selection        done                   
  compatibility-analysis   waiting for approval   done but not approved, or changed since the approval
  architecture-design      in progress            
  implementation-plan      blocked                needs compatibility-analysis
... (5 more lines)
[exit 0]
```

```console
$ python3 $FM/approvals.py approve-phase --mixer mixer/ --phase compatibility --granted-by 'demo operator (stands in for the user)' --user-confirmed
phase compatibility approved by demo operator (stands in for the user) (fingerprint 415635483583...)
[exit 0]
```

```console
$ python3 $FM/approvals.py approve-phase --mixer mixer/ --phase architecture --granted-by 'demo operator (stands in for the user)' --user-confirmed
phase architecture approved by demo operator (stands in for the user) (fingerprint c22830d59d8b...)
[exit 0]
```

```console
$ python3 $FM/checkpoint.py mixer/ --phase architecture
CP5 for architecture: snapshot:checkpoints/CP5
[exit 0]
```

```console
$ python3 $FM/fm.py complete architecture-design
architecture-design: done; report mixer/architecture.md
TagNotes (FM-b6cfaf5c73), 2 source(s)
  reconnaissance           done                   
  feature-extraction       done                   
... (9 more lines)
[exit 0]
```

## implementation-plan

```console
$ python3 $FM/fm.py begin implementation-plan
implementation-plan: started. Follow engines/implementation.md (section 1b); then run `fm.py complete implementation-plan`
[exit 0]
```

Starting from the template, the plan still has its placeholders and is refused:

```console
$ python3 $FM/fm.py complete implementation-plan
implementation-plan: not done
  - the plan still has template placeholders: <A:path/in/source.py, only where project.json code_reuse allows it>, <First feature of the core loop>, <Project skeleton: app factory,
  - no unit implements U02
[exit 1]
```

Filled in, it is valid but waits for the user:

```console
$ python3 $FM/fm.py complete implementation-plan
implementation-plan: not done
  - the plan (fingerprint 1dcce8d6919a) is waiting for the user's approval. Show them mixer/implementation-plan.md; after their yes: python3 scripts/approvals.py approve-plan --mix
[exit 1]
```

```console
$ python3 $FM/fm.py report implementation-plan
mixer/implementation-plan.md
[exit 0]
```

Shown `mixer/implementation-plan.md`, the user said yes:

```console
$ python3 $FM/approvals.py approve-plan --mixer mixer/ --granted-by 'demo operator (stands in for the user)' --user-confirmed
implementation plan approved by demo operator (stands in for the user): A01 (fingerprint 1dcce8d6919a...)
[exit 0]
```

```console
$ python3 $FM/fm.py complete implementation-plan
implementation-plan: done; report mixer/implementation-plan.md
TagNotes (FM-b6cfaf5c73), 2 source(s)
  reconnaissance           done                   
  feature-extraction       done                   
... (9 more lines)
[exit 0]
```

## implementation

```console
$ python3 $FM/fm.py begin implementation
implementation: started. Follow engines/implementation.md; then run `fm.py complete implementation`
[exit 0]
```

The tests that will prove each unified feature are listed in the merge plan first (the implementation engine's order; listing them does not change the approved selection):

```console
$ python3 $FM/fm.py status
TagNotes (FM-b6cfaf5c73), 2 source(s)
  reconnaissance           done                   
  feature-extraction       done                   
  feature-selection        done                   
... (8 more lines)
[exit 0]
```

A patch outside the plan is refused before anything is written:

```console
$ python3 $FM/patches.py new --mixer mixer/ --target app --id P00 --title 'no unit'
refused: the patch belongs to no unit of the implementation plan: create it with --unit IU###
[exit 1]
```

```console
$ python3 $FM/patches.py new --mixer mixer/ --target app --id P00 --title 'unknown unit' --unit IU009
refused: unit IU009 is not in the implementation plan
[exit 1]
```

```console
$ python3 $FM/patches.py new --mixer mixer/ --target app --id P01 --title 'IU001 storage and notes (adapted from Jotter)' --unit IU001
created P01 for app
[exit 0]
```

```console
$ python3 $FM/patches.py stage --mixer mixer/ --id P01 --path .env.example --from operator/draft/IU001/.env.example --reason 'the optional settings (D02)' --features U01 --risk 'new file'
staged add .env.example
[exit 0]
```

```console
$ python3 $FM/patches.py stage --mixer mixer/ --id P01 --path README.md --from operator/draft/IU001/README.md --reason 'how to run it and where the data lives' --features U01 --risk 'new file'
staged add README.md
[exit 0]
```

```console
$ python3 $FM/patches.py stage --mixer mixer/ --id P01 --path pyproject.toml --from operator/draft/IU001/pyproject.toml --reason 'package metadata, no dependencies (D03)' --features U01 --risk 'new file'
staged add pyproject.toml
[exit 0]
```

```console
$ python3 $FM/patches.py stage --mixer mixer/ --id P01 --path tagnotes/__init__.py --from operator/draft/IU001/tagnotes/__init__.py --reason 'package and version' --features U01 --risk 'new file'
staged add tagnotes/__init__.py
[exit 0]
```

```console
$ python3 $FM/patches.py stage --mixer mixer/ --id P01 --path tagnotes/db.py --from operator/draft/IU001/tagnotes/db.py --reason 'one database file, foreign keys on (D02)' --features U01 --risk 'new file'
staged add tagnotes/db.py
[exit 0]
```

```console
$ python3 $FM/patches.py stage --mixer mixer/ --id P01 --path tagnotes/notes.py --from operator/draft/IU001/tagnotes/notes.py --reason 'add, list, delete, adapted from Jotter'"'"'s notes.py' --features U01 --risk 'new file'
staged add tagnotes/notes.py
[exit 0]
```

```console
$ python3 $FM/patches.py stage --mixer mixer/ --id P01 --path tagnotes/schema.sql --from operator/draft/IU001/tagnotes/schema.sql --reason 'note table (A); label table with the foreign key (D01)' --features U01 --risk 'new file'
staged add tagnotes/schema.sql
[exit 0]
```

```console
$ python3 $FM/patches.py stage --mixer mixer/ --id P01 --path tests/__init__.py --from operator/draft/IU001/tests/__init__.py --reason 'test package' --features U01 --risk 'new file'
staged add tests/__init__.py
[exit 0]
```

```console
$ python3 $FM/patches.py stage --mixer mixer/ --id P01 --path tests/test_notes.py --from operator/draft/IU001/tests/test_notes.py --reason 'behaviour tests' --features U01 --risk 'new file'
staged add tests/test_notes.py
[exit 0]
```

```console
$ python3 $FM/patches.py build --mixer mixer/ --id P01
built P01: 9 file(s), fingerprint 2b50b57d10c0..., 0 importing file(s) in the regression surface
[exit 0]
```

```console
$ python3 $FM/patches.py validate --mixer mixer/ --id P01
P01: valid
[exit 0]
```

```console
$ python3 $FM/patches.py scope --mixer mixer/ --id P01
Approval needed to apply P01 (IU001 storage and notes (adapted from Jotter)) in app/ (paths below are where the files are written, from the project folder): add app/.env.example, a
After the user's yes:
  python3 approvals.py grant --mixer mixer/ --action apply-patch --cwd app --command-json '["patches.py", "apply", "P01", "2b50b57d10c06c10a1533a6db7a34436c3a8649dc71079fbab0ca3673
[exit 0]
```

```console
$ python3 $FM/approvals.py grant --mixer mixer/ --action apply-patch --cwd app --command-json '["patches.py", "apply", "P01", "2b50b57d10c06c10a1533a6db7a34436c3a8649dc71079fbab0ca3673a31c0e8"]' --granted-by 'demo operator (stands in for the user)' --user-confirmed --uses 1
granted A02: the command patches.py apply P01 2b50b57d10c06c10a1533a6db7a34436c3a8649dc71079fbab0ca3673a31c0e8 in app (expires 2026-11-14T03:28:32+00:00, 1 use(s))
[exit 0]
```

```console
$ python3 $FM/patches.py apply --mixer mixer/ --id P01 --approval A02
applied P01: add app/.env.example, add app/README.md, add app/pyproject.toml, add app/tagnotes/__init__.py, add app/tagnotes/db.py, add app/tagnotes/notes.py, add app/tagnotes/sche
[exit 0]
```

A file that IU002 does not list is refused at validation:

```console
$ python3 $FM/patches.py new --mixer mixer/ --target app --id P90 --title 'label counts slipped into IU002' --unit IU002
created P90 for app
[exit 0]
```

```console
$ python3 $FM/patches.py stage --mixer mixer/ --id P90 --path tagnotes/counts.py --from operator/draft/IU002/tagnotes/labels.py --reason 'not in the plan' --features U02 --risk none
staged add tagnotes/counts.py
[exit 0]
```

```console
$ python3 $FM/patches.py build --mixer mixer/ --id P90
built P90: 1 file(s), fingerprint 0ef983c89003..., 0 importing file(s) in the regression surface
[exit 0]
```

```console
$ python3 $FM/patches.py validate --mixer mixer/ --id P90
error: app/tagnotes/counts.py: unit IU002 does not list it under 'create' (change the plan and have it approved again, or use the unit that does)
P90: NOT valid
[exit 1]
```

(P90 was never approved or applied; its folder was discarded, and its created and built events stay in patches/history.jsonl.)

```console
$ python3 $FM/patches.py new --mixer mixer/ --target app --id P02 --title 'IU002 labels on notes (rebuilt from Labeller)' --unit IU002
created P02 for app
[exit 0]
```

```console
$ python3 $FM/patches.py stage --mixer mixer/ --id P02 --path tagnotes/labels.py --from operator/draft/IU002/tagnotes/labels.py --reason 'labels on note ids, rebuilt from Labeller'"'"'s labels.py (D01)' --features U02 --risk 'changes the unit'"'"'s files'
staged add tagnotes/labels.py
[exit 0]
```

```console
$ python3 $FM/patches.py stage --mixer mixer/ --id P02 --path tagnotes/schema.sql --from operator/draft/IU002/tagnotes/schema.sql --reason 'note table (A); label table with the foreign key (D01)' --features U02 --risk 'changes the unit'"'"'s files'
staged modify tagnotes/schema.sql
[exit 0]
```

```console
$ python3 $FM/patches.py stage --mixer mixer/ --id P02 --path tests/test_labels.py --from operator/draft/IU002/tests/test_labels.py --reason 'behaviour tests' --features U02 --risk 'changes the unit'"'"'s files'
staged add tests/test_labels.py
[exit 0]
```

```console
$ python3 $FM/patches.py build --mixer mixer/ --id P02
built P02: 3 file(s), fingerprint 536ceeb05f39..., 0 importing file(s) in the regression surface
[exit 0]
```

```console
$ python3 $FM/patches.py validate --mixer mixer/ --id P02
P02: valid
[exit 0]
```

```console
$ python3 $FM/patches.py scope --mixer mixer/ --id P02
Approval needed to apply P02 (IU002 labels on notes (rebuilt from Labeller)) in app/ (paths below are where the files are written, from the project folder): add app/tagnotes/labels
After the user's yes:
  python3 approvals.py grant --mixer mixer/ --action apply-patch --cwd app --command-json '["patches.py", "apply", "P02", "536ceeb05f39a97bdd737e6d93dd129cd6e52f810a67a12eb8e4af3a4
[exit 0]
```

```console
$ python3 $FM/approvals.py grant --mixer mixer/ --action apply-patch --cwd app --command-json '["patches.py", "apply", "P02", "536ceeb05f39a97bdd737e6d93dd129cd6e52f810a67a12eb8e4af3a40fcb3b2"]' --granted-by 'demo operator (stands in for the user)' --user-confirmed --uses 1
granted A03: the command patches.py apply P02 536ceeb05f39a97bdd737e6d93dd129cd6e52f810a67a12eb8e4af3a40fcb3b2 in app (expires 2026-11-14T03:28:32+00:00, 1 use(s))
[exit 0]
```

```console
$ python3 $FM/patches.py apply --mixer mixer/ --id P02 --approval A03
applied P02: add app/tagnotes/labels.py, modify app/tagnotes/schema.sql, add app/tests/test_labels.py
[exit 0]
```

```console
$ python3 $FM/patches.py new --mixer mixer/ --target app --id P03 --title 'IU003 the tagnotes command and the journey test' --unit IU003
created P03 for app
[exit 0]
```

```console
$ python3 $FM/patches.py stage --mixer mixer/ --id P03 --path README.md --from operator/draft/IU003/README.md --reason 'how to run it and where the data lives' --features U01,U02 --risk 'changes the unit'"'"'s files'
staged modify README.md
[exit 0]
```

```console
$ python3 $FM/patches.py stage --mixer mixer/ --id P03 --path tagnotes/__main__.py --from operator/draft/IU003/tagnotes/__main__.py --reason 'python -m tagnotes' --features U01,U02 --risk 'changes the unit'"'"'s files'
staged add tagnotes/__main__.py
[exit 0]
```

```console
$ python3 $FM/patches.py stage --mixer mixer/ --id P03 --path tagnotes/cli.py --from operator/draft/IU003/tagnotes/cli.py --reason 'the tagnotes command, argparse (D03)' --features U01,U02 --risk 'changes the unit'"'"'s files'
staged add tagnotes/cli.py
[exit 0]
```

```console
$ python3 $FM/patches.py stage --mixer mixer/ --id P03 --path tests/test_journey.py --from operator/draft/IU003/tests/test_journey.py --reason 'behaviour tests' --features U01,U02 --risk 'changes the unit'"'"'s files'
staged add tests/test_journey.py
[exit 0]
```

```console
$ python3 $FM/patches.py build --mixer mixer/ --id P03
built P03: 4 file(s), fingerprint d1d8cc78446c..., 0 importing file(s) in the regression surface
[exit 0]
```

```console
$ python3 $FM/patches.py validate --mixer mixer/ --id P03
P03: valid
[exit 0]
```

```console
$ python3 $FM/patches.py scope --mixer mixer/ --id P03
Approval needed to apply P03 (IU003 the tagnotes command and the journey test) in app/ (paths below are where the files are written, from the project folder): modify app/README.md,
After the user's yes:
  python3 approvals.py grant --mixer mixer/ --action apply-patch --cwd app --command-json '["patches.py", "apply", "P03", "d1d8cc78446c0b3b050ee9490c3971ec645c4c1b77a79985f419b6d21
[exit 0]
```

```console
$ python3 $FM/approvals.py grant --mixer mixer/ --action apply-patch --cwd app --command-json '["patches.py", "apply", "P03", "d1d8cc78446c0b3b050ee9490c3971ec645c4c1b77a79985f419b6d217f86952"]' --granted-by 'demo operator (stands in for the user)' --user-confirmed --uses 1
granted A04: the command patches.py apply P03 d1d8cc78446c0b3b050ee9490c3971ec645c4c1b77a79985f419b6d217f86952 in app (expires 2026-11-14T03:28:33+00:00, 1 use(s))
[exit 0]
```

```console
$ python3 $FM/patches.py apply --mixer mixer/ --id P03 --approval A04
applied P03: modify app/README.md, add app/tagnotes/__main__.py, add app/tagnotes/cli.py, add app/tests/test_journey.py
[exit 0]
```

```console
$ python3 $FM/approvals.py request --mixer mixer/ --action run-tests --cwd app --unittest tests
Approval needed for action 'run-tests': the Python unittest suite in app/tests (top folder .).
Ask the user for a clear yes to exactly this, then run the same command with 'grant'.
{
  "action": "run-tests",
  "scope": {
    "cwd": "app",
    "runner": "unittest",
    "unittest": {
... (5 more lines)
[exit 0]
```

```console
$ python3 $FM/approvals.py grant --mixer mixer/ --action run-tests --cwd app --unittest tests --granted-by 'demo operator (stands in for the user)' --user-confirmed --uses 1
granted A05: the Python unittest suite in app/tests (top folder .) (expires 2026-11-14T03:28:33+00:00, 1 use(s))
[exit 0]
```

```console
$ python3 $FM/run_tests.py --mixer mixer/ --cwd app --unittest tests --approval A05
run 20261113T192833394486Z-091e7e: exited, exit 0, verdict passed; 11 passed, 0 failed, 0 skipped, 0 not executed
[exit 0]
```

```console
$ python3 $FM/verify_tests.py mixer/
tests: passed 11
features: verified 6
the report matches its execution evidence
[exit 0]
```

```console
$ python3 $FM/verify_build.py --mixer mixer/ --cwd app/ --plan
In-process checks (no approval needed): syntax, imports, dependencies, configuration, security, tests
  external: ruff check --no-cache --isolated --select E9,F63,F7,F82 --output-format concise .
  external: bandit -q -r . -f json -x ./tests,./test,./node_modules

After the user's yes:
  python3 approvals.py grant --mixer mixer/ --action run-checks --cwd app --command-json '["verify_build.py", "plan", "b506cdd99bc1e17e99fa42a9f2b6e30d476aae31a85a2aaf11f13fd4dedbe
[exit 0]
```

```console
$ python3 $FM/approvals.py grant --mixer mixer/ --action run-checks --cwd app --command-json '["verify_build.py", "plan", "b506cdd99bc1e17e99fa42a9f2b6e30d476aae31a85a2aaf11f13fd4dedbeb74"]' --granted-by 'demo operator (stands in for the user)' --user-confirmed --uses 1
granted A06: the command verify_build.py plan b506cdd99bc1e17e99fa42a9f2b6e30d476aae31a85a2aaf11f13fd4dedbeb74 in app (expires 2026-11-14T03:28:33+00:00, 1 use(s))
[exit 0]
```

```console
$ python3 $FM/verify_build.py --mixer mixer/ --cwd app/ --approval A06 --write
passed                 bandit: 
passed                 configuration: 2 env var(s) read, 2 documented
passed                 dependencies: 0 declared, 0 import(s) satisfied
passed                 imports: 14 file(s) indexed
passed                 ruff: 
passed                 security: 0 confirmed high/critical, 0 potential (bandit merged)
passed                 syntax: 10 python, 0 json, 1 toml file(s) parsed
passed                 tests: 11 passed, 0 failed in verified run 20261113T192833394486Z-091e7e
overall: passed
[exit 0]
```

```console
$ python3 $FM/checkpoint.py mixer/ --phase implementation --include-target
CP6 for implementation: snapshot:checkpoints/CP6; target:app
[exit 0]
```

```console
$ python3 $FM/fm.py complete implementation
implementation: done; report mixer/implementation-log.md
TagNotes (FM-b6cfaf5c73), 2 source(s)
  reconnaissance           done                   
  feature-extraction       done                   
  feature-selection        done                   
  compatibility-analysis   done                   
... (7 more lines)
[exit 0]
```

## security-audit

```console
$ python3 $FM/fm.py begin security-audit
security-audit: started. Follow engines/security.md (section 8, the built app); then run `fm.py complete security-audit`
[exit 0]
```

```console
$ python3 $FM/code_intel.py scan app --out mixer/build/app-intel.json --md mixer/build/app-intel.md --app T
14 files, 33 symbols, 0 routes, 2 entities, 1 frameworks -> mixer/build/app-intel.json
[exit 0]
```

```console
$ python3 $FM/security_audit.py app --intel mixer/build/app-intel.json --out mixer/build/app-security-audit.json --md mixer/build/app-security-audit.md
confirmed: 0 (none); potential: 0
[exit 0]
```

```console
$ python3 $FM/fm.py complete security-audit
security-audit: done; report mixer/security-report.md
TagNotes (FM-b6cfaf5c73), 2 source(s)
  reconnaissance           done                   
  feature-extraction       done                   
... (9 more lines)
[exit 0]
```

## verification

```console
$ python3 $FM/fm.py begin verification
verification: started. Follow engines/validation.md; then run `fm.py complete verification`
[exit 0]
```

```console
$ python3 $FM/evidence_registry.py import --mixer mixer/
imported 11 claim(s)
[exit 0]
```

```console
$ python3 $FM/evidence_registry.py verify --mixer mixer/ --write
VERIFIED 4, PARTIALLY_VERIFIED 7, INFERRED 0, UNVERIFIED 0, CONFLICTING 0, OUTDATED 0
[exit 0]
```

```console
$ python3 $FM/traceability.py mixer/ --write
verified 2, failing 0, implemented-unverified 0, planned 0, untraceable 0; gaps: none
[exit 0]
```

The verified run proves both unified features; their validation field (a progress field) follows it:

```console
$ python3 $FM/checkpoint.py mixer/ --phase integration --include-target
CP7 for integration: snapshot:checkpoints/CP7; target:app
[exit 0]
```

```console
$ python3 $FM/fm.py complete verification
verification: done; report mixer/verification-report.md
TagNotes (FM-b6cfaf5c73), 2 source(s)
  reconnaissance           done                   
  feature-extraction       done                   
  feature-selection        done                   
  compatibility-analysis   done                   
... (7 more lines)
[exit 0]
```

## final-report

```console
$ python3 $FM/fm.py begin final-report
final-report: started. Follow engines/validation.md (Final report); then run `fm.py complete final-report`
[exit 0]
```

```console
$ python3 $FM/fm.py complete final-report
final-report: done; report mixer/final-report.md
TagNotes (FM-b6cfaf5c73), 2 source(s)
  reconnaissance           done                   
  feature-extraction       done                   
  feature-selection        done                   
  compatibility-analysis   done                   
  architecture-design      done                   
  implementation-plan      done                   
  implementation           done                   
  security-audit           done                   
  verification             done                   
  final-report             done                   
every step is done
[exit 0]
```

```console
$ python3 $FM/validate_project.py mixer/
checked up to: integration
integration is complete and valid
[exit 0]
```

```console
$ python3 $FM/fm.py route -- /feature-mixer
{"command": "status", "args": ""}
[exit 0]
```

```console
$ python3 $FM/fm.py status
TagNotes (FM-b6cfaf5c73), 2 source(s)
  reconnaissance           done                   
  feature-extraction       done                   
  feature-selection        done                   
  compatibility-analysis   done                   
  architecture-design      done                   
  implementation-plan      done                   
  implementation           done                   
  security-audit           done                   
  verification             done                   
  final-report             done                   
every step is done
[exit 0]
```
