# Dependency graph

| app | direct | indirect | optional | missing | transitive-only | unlocked | import cycles | lockfiles |
|---|---|---|---|---|---|---|---|---|
| A | 0 | 0 | 0 | 2 | 0 | 0 | 0 | none |
| B | 39 | 648 | 0 | 0 | 0 | 0 | 1 | package-lock.json |

## Conflicts and findings

- **high** `missing-dependency` A:express-session: A imports 'express-session' (index.js) but no manifest declares it and no lockfile provides it
- **high** `missing-dependency` A:pbkdf2-password: A imports 'pbkdf2-password' (index.js) but no manifest declares it and no lockfile provides it
- **medium** `circular-import` B:src/app/routes/article/article.model.ts->src/app/routes/article/comment.model.ts->src/app/routes/article/article.model.ts: files of B import each other in a loop: src/app/routes/article/article.model.ts -> src/app/routes/article/comment.model.ts -> src/app/routes/article/article.model.ts (can fail at import time, and blocks moving one file without the other)
- **info** `circular-package` B:@nrwl/devkit->@nx/devkit->@nrwl/devkit: packages in B's lockfile depend on each other in a loop: @nrwl/devkit -> @nx/devkit -> @nrwl/devkit
- **info** `circular-package` B:@nrwl/esbuild->@nx/esbuild->@nrwl/esbuild: packages in B's lockfile depend on each other in a loop: @nrwl/esbuild -> @nx/esbuild -> @nrwl/esbuild
- **info** `circular-package` B:@nrwl/js->@nx/js->@nrwl/js: packages in B's lockfile depend on each other in a loop: @nrwl/js -> @nx/js -> @nrwl/js
- **info** `circular-package` B:@nrwl/tao->nx->@nrwl/tao: packages in B's lockfile depend on each other in a loop: @nrwl/tao -> nx -> @nrwl/tao
- **info** `circular-package` B:@nrwl/workspace->@nx/workspace->@nrwl/workspace: packages in B's lockfile depend on each other in a loop: @nrwl/workspace -> @nx/workspace -> @nrwl/workspace
- **info** `module-coupling` B:src/app->src/prisma->src/app: folders of B depend on each other in both directions: src/app -> src/prisma -> src/app (no single file imports in a loop unless listed as circular-import)

## Shared packages


## Runtimes and external services

- A: none found
- B: node *
- service Database: B
- service host:api.realworld.io: B

## Limits

- imports are static (index_repo.py): plugins, config-loaded and computed imports are not seen
- Java and Rust imports are not mapped to artifacts, so nothing is called missing for them
- pnpm-lock.yaml is read for names and versions only (no edges)
- a lockfile records what was resolved once; it is not re-resolved here (no network)
