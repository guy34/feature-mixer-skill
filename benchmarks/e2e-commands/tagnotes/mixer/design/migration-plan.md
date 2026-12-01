# TagNotes: migration plan

Nothing is imported in this run: TagNotes starts with an empty database. The schema is created on first connect.

| Migration | Entity | Step | Risk | Data that could be lost | Approval |
| --- | --- | --- | --- | --- | --- |
| new database | note, label | create the schema on an empty file | low | none (empty) | with the architecture |

An import of existing Jotter and Labeller files would need the user's approval (action `migration`) and is not
planned: Labeller's items are free text and would need matching to note ids first.
