# Resolution options

2 open conflict(s); 0 cannot be integrated without choosing, dropping or deferring a feature.

Strategies are ranked by data-loss risk, risk, reversibility and effort. The user decides.

## database:workflow:label-item (high, architecture)

- **Why it matters:** The sources enforce different values for the same rule; one feature's behaviour changes after the merge.
- **Required modifications:** choose one value with the user, or make it a setting
- **Verification:** tests encode the chosen value
- **Integrable:** yes
- **Safest option:** configurable

| option | risk | effort | reversibility | data loss | feasible | verify |
|---|---|---|---|---|---|---|
| Make the differing behaviour a setting with a documented default | low | S | easy | none | yes | tests for each setting value; the default matches the user's decision |
| Drop one of the features | low | S | easy | none | yes | menu and merge plan updated; traceability shows the feature dropped |
| Choose one requirement with the user; the other side changes or is dropped | medium | S | moderate | none | yes | the decision is recorded in compat/resolutions.json with approval; tests encode the chosen requirement |

## deployment:env-collision:XDG_DATA_HOME (low, deployment)

- **Why it matters:** Two sources use the same setting name or port for different things; one overrides the other at deploy time.
- **Required modifications:** rename or namespace the setting / port; document every setting in .env.example
- **Verification:** start-up with both features configured; config validation in verify_build.py
- **Integrable:** yes
- **Safest option:** namespace

| option | risk | effort | reversibility | data loss | feasible | verify |
|---|---|---|---|---|---|---|
| Rename or namespace one side (path, table, env var, port) | low | S | easy | none | yes | re-run check_compatibility.py / compat_matrix.py: the collision is gone; tests of both features pass on the new names; update every client of the old name |
| Make the differing behaviour a setting with a documented default | low | S | easy | none | yes | tests for each setting value; the default matches the user's decision |
| Drop one of the features | low | S | easy | none | yes | menu and merge plan updated; traceability shows the feature dropped |
