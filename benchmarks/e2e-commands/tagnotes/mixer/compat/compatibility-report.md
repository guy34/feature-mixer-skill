# Compatibility report

Scope: kept features only. Apps: A, B.

| Severity | Count |
|---|---|
| high | 1 |

## database:workflow:label-item

- **Conflict:** B labels free-text items that nothing checks; A deletes notes by id. Merged as they are, labels would point at notes that no longer exist, and a typo would label a note that does not exist
- **Affected applications:** A, B
- **Affected features:** M03, M04
- **Severity:** high
- **Possible solutions:** Labels reference note ids with a foreign key, ON DELETE CASCADE; Keep free-text items and clean up labels on delete in code
- **Recommended resolution:** Labels reference note ids with a foreign key, ON DELETE CASCADE
- **User approval required:** yes
- **Status:** resolved (Labels reference note ids (label.note_id -> note.id, ON DELETE CASCADE); labelling a missing note is an error (D01))

## Migrations

Data-loss risk per step: none, low (every value kept), high (values can be lost, changed or rejected). Nothing here is ever run without the user's approval.

| Entity | Apps | Steps | Risk | Data that could be lost | Approved |
|---|---|---|---|---|---|
| note | A | merge rows from every source into one table (low) | low | - | no |
| label | B | B.label.item: text to integer can lose or reject values (high) | high | item | yes |
