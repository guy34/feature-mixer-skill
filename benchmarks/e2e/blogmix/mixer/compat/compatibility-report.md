# Compatibility report

Scope: kept features only. Apps: A, B.

| Severity | Count |
|---|---|
| high | 1 |
| medium | 1 |

## database:entity-meaning:user

- **Conflict:** user may not mean the same thing in A, B: A and B share 1 of 6 non-generic fields
- **Affected applications:** A, B
- **Affected features:** not linked to a feature
- **Severity:** high
- **Possible solutions:** Keep them as separate entities with distinct names (for example UserAccount and LedgerAccount); Merge them only if the user confirms they describe the same thing
- **Recommended resolution:** Ask the user; never merge entities because their names match
- **User approval required:** yes
- **Status:** resolved (Both mean a member account. The unified user table is A's (id, username, password hash); B's email, about_me, last_seen, message and token fields are not carried over: profiles (M10) are deferred and email is outside the slice (D03).)

## database:duplicate-entity:user

- **Conflict:** user exists in A:user, B:user; fields not shared: about_me (only B), email (only B), last_seen (only B), password (only A), password_hash (only B)
- **Affected applications:** A, B
- **Affected features:** not linked to a feature
- **Severity:** medium
- **Possible solutions:** Merge into one table holding the fields kept features need; Keep separate tables if the two only share a name, and rename one
- **Recommended resolution:** Merge only once it is confirmed they mean the same thing; then list every field's origin in architecture.json
- **User approval required:** no
- **Status:** resolved (Same as D03: one user table, A's.)

## Migrations

Data-loss risk per step: none, low (every value kept), high (values can be lost, changed or rejected). Nothing here is ever run without the user's approval.

| Entity | Apps | Steps | Risk | Data that could be lost | Approved |
|---|---|---|---|---|---|
| user | A, B | add fields that only some sources have: about_me (only B), email (only B), last_seen (only B), password (only A), password_hash (only B) (low); B.user fields not kept in user: email, about_me, last_seen (high) | high | about_me, email, last_seen | yes |
| post | A | merge rows from every source into one table (low) | low | - | no |
| follows | B | merge rows from every source into one table (low) | low | - | no |
