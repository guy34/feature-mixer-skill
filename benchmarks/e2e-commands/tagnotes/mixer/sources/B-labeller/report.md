# Labeller (B): reverse-engineering report

App id: B · Access: own-code · Licence: MIT · Code reuse: allowed
Coverage: complete · Size: S

## Summary

Labeller puts normalised labels on any named item and finds items by label, through a small click CLI.

## Sources used

| Ref | Kind | Location | Accessed | Notes |
| --- | --- | --- | --- | --- |
| B-R01 | local-directory | sources/labeller | 2026-11-14 | the user's own code, MIT (LICENSE) |

## Evidence

| Id | Source | Basis | Locator | What it shows |
| --- | --- | --- | --- | --- |
| B-E01 | B-R01 | observed | `sources/labeller/labeller/schema.sql:1` | label table: (item TEXT, name TEXT) primary key, added |
| B-E02 | B-R01 | observed | `sources/labeller/labeller/labels.py:8` | normalise: trimmed, lower case, spaces to dashes; letters, digits, dashes, at most 30 |
| B-E03 | B-R01 | observed | `sources/labeller/labeller/labels.py:15` | add_label: INSERT OR IGNORE, so adding twice has no effect |
| B-E04 | B-R01 | observed | `sources/labeller/labeller/labels.py:21` | remove_label: removing a missing label has no effect |
| B-E05 | B-R01 | observed | `sources/labeller/labeller/labels.py:27` | items_with: items carrying a label, sorted |
| B-E06 | B-R01 | observed | `sources/labeller/labeller/labels.py:31` | counts: label usage, most used first |
| B-E07 | B-R01 | observed | `sources/labeller/labeller/cli.py:7` | click CLI: add, rm, find, counts; database from LABELLER_DB |
| B-E08 | B-R01 | observed | `mixer/sources/B-labeller/security-audit.json` | security_audit.py: no findings |

## Features

### B-F001 Label an item

- **Evidence:** B-E01, B-E02, B-E03, B-E07
- **Description:** Put a label on any named item.
- **Observed behaviour:** `label add ITEM LABEL`.
- **Business logic:** Label normalised; adding twice has no effect.
- **Data requirements:** ['label(item, name)']
- **Dependencies:** none
- **Basis / confidence:** observed / high

### B-F002 Remove a label

- **Evidence:** B-E04, B-E07
- **Description:** Take a label off an item.
- **Observed behaviour:** `label rm ITEM LABEL`.
- **Business logic:** Removing a label the item lacks has no effect.
- **Data requirements:** ['label']
- **Dependencies:** B-F001
- **Basis / confidence:** observed / high

### B-F003 Find items by label

- **Evidence:** B-E05, B-E07
- **Description:** List the items that carry a label.
- **Observed behaviour:** `label find LABEL` prints items, sorted.
- **Business logic:** The label is normalised before the search.
- **Data requirements:** ['label']
- **Dependencies:** B-F001
- **Basis / confidence:** observed / high

### B-F004 Label counts

- **Evidence:** B-E06, B-E07
- **Description:** How often each label is used.
- **Observed behaviour:** `label counts`.
- **Business logic:** Most used first, ties by name.
- **Data requirements:** ['label']
- **Dependencies:** B-F001
- **Basis / confidence:** observed / high

## Data model

- `label`: item text, name text, added timestamp (B-E01)

## Unknowns

- Items are free text: nothing checks that an item exists anywhere
