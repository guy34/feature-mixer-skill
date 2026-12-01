# Dependency graph

| app | direct | indirect | optional | missing | transitive-only | unlocked | import cycles | lockfiles |
|---|---|---|---|---|---|---|---|---|
| A | 1 | 0 | 0 | 0 | 0 | 0 | 0 | none |
| B | 1 | 0 | 0 | 0 | 0 | 0 | 0 | none |

## Conflicts and findings

- none

## Shared packages

- click (python): A direct >=8.1; B direct >=8.1

## Runtimes and external services

- A: python >=3.8
- B: python >=3.8

## Limits

- imports are static (index_repo.py): plugins, config-loaded and computed imports are not seen
- Java and Rust imports are not mapped to artifacts, so nothing is called missing for them
- pnpm-lock.yaml is read for names and versions only (no edges)
- a lockfile records what was resolved once; it is not re-resolved here (no network)
