# Compatibility report

Scope: kept features only. Apps: A, B.

| Severity | Count |
|---|---|

## Migrations

Data-loss risk per step: none, low (every value kept), high (values can be lost, changed or rejected). Nothing here is ever run without the user's approval.

| Entity | Apps | Steps | Risk | Data that could be lost | Approved |
|---|---|---|---|---|---|
| article | B | merge rows from every source into one table (low) | low | - | no |
| comment | B | B.Comment fields not kept in comment: updatedAt (high) | high | updatedAt | yes |
