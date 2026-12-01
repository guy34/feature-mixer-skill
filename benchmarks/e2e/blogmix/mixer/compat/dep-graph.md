# Dependency graph

| app | direct | indirect | optional | missing | transitive-only | unlocked | import cycles | lockfiles |
|---|---|---|---|---|---|---|---|---|
| A | 2 | 0 | 1 | 0 | 2 | 0 | 0 | none |
| B | 54 | 0 | 0 | 0 | 0 | 0 | 16 | none |

## Conflicts and findings

- **medium** `circular-import` B:app/__init__.py->app/api/__init__.py->app/api/tokens.py->app/__init__.py: files of B import each other in a loop: app/__init__.py -> app/api/__init__.py -> app/api/tokens.py -> app/__init__.py (can fail at import time, and blocks moving one file without the other)
- **medium** `circular-import` B:app/__init__.py->app/api/__init__.py->app/api/tokens.py->app/api/auth.py->app/__init__.py: files of B import each other in a loop: app/__init__.py -> app/api/__init__.py -> app/api/tokens.py -> app/api/auth.py -> app/__init__.py (can fail at import time, and blocks moving one file without the other)
- **medium** `circular-import` B:app/__init__.py->app/api/__init__.py->app/api/tokens.py->app/api/auth.py->app/models.py->app/__init__.py: files of B import each other in a loop: app/__init__.py -> app/api/__init__.py -> app/api/tokens.py -> app/api/auth.py -> app/models.py -> app/__init__.py (can fail at import time, and blocks moving one file without the other)
- **medium** `circular-import` B:app/__init__.py->app/api/__init__.py->app/api/users.py->app/__init__.py: files of B import each other in a loop: app/__init__.py -> app/api/__init__.py -> app/api/users.py -> app/__init__.py (can fail at import time, and blocks moving one file without the other)
- **medium** `circular-import` B:app/__init__.py->app/auth/__init__.py->app/auth/routes.py->app/__init__.py: files of B import each other in a loop: app/__init__.py -> app/auth/__init__.py -> app/auth/routes.py -> app/__init__.py (can fail at import time, and blocks moving one file without the other)
- **medium** `circular-import` B:app/__init__.py->app/auth/__init__.py->app/auth/routes.py->app/auth/email.py->app/email.py->app/__init__.py: files of B import each other in a loop: app/__init__.py -> app/auth/__init__.py -> app/auth/routes.py -> app/auth/email.py -> app/email.py -> app/__init__.py (can fail at import time, and blocks moving one file without the other)
- **medium** `circular-import` B:app/__init__.py->app/auth/__init__.py->app/auth/routes.py->app/auth/forms.py->app/__init__.py: files of B import each other in a loop: app/__init__.py -> app/auth/__init__.py -> app/auth/routes.py -> app/auth/forms.py -> app/__init__.py (can fail at import time, and blocks moving one file without the other)
- **medium** `circular-import` B:app/__init__.py->app/errors/__init__.py->app/errors/handlers.py->app/__init__.py: files of B import each other in a loop: app/__init__.py -> app/errors/__init__.py -> app/errors/handlers.py -> app/__init__.py (can fail at import time, and blocks moving one file without the other)
- **medium** `circular-import` B:app/__init__.py->app/main/__init__.py->app/main/routes.py->app/__init__.py: files of B import each other in a loop: app/__init__.py -> app/main/__init__.py -> app/main/routes.py -> app/__init__.py (can fail at import time, and blocks moving one file without the other)
- **medium** `circular-import` B:app/__init__.py->app/main/__init__.py->app/main/routes.py->app/main/forms.py->app/__init__.py: files of B import each other in a loop: app/__init__.py -> app/main/__init__.py -> app/main/routes.py -> app/main/forms.py -> app/__init__.py (can fail at import time, and blocks moving one file without the other)
- **medium** `circular-import` B:app/api/__init__.py->app/api/errors.py->app/api/__init__.py: files of B import each other in a loop: app/api/__init__.py -> app/api/errors.py -> app/api/__init__.py (can fail at import time, and blocks moving one file without the other)
- **medium** `circular-import` B:app/api/__init__.py->app/api/tokens.py->app/api/__init__.py: files of B import each other in a loop: app/api/__init__.py -> app/api/tokens.py -> app/api/__init__.py (can fail at import time, and blocks moving one file without the other)
- **medium** `circular-import` B:app/api/__init__.py->app/api/users.py->app/api/__init__.py: files of B import each other in a loop: app/api/__init__.py -> app/api/users.py -> app/api/__init__.py (can fail at import time, and blocks moving one file without the other)
- **medium** `circular-import` B:app/auth/__init__.py->app/auth/routes.py->app/auth/__init__.py: files of B import each other in a loop: app/auth/__init__.py -> app/auth/routes.py -> app/auth/__init__.py (can fail at import time, and blocks moving one file without the other)
- **medium** `circular-import` B:app/errors/__init__.py->app/errors/handlers.py->app/errors/__init__.py: files of B import each other in a loop: app/errors/__init__.py -> app/errors/handlers.py -> app/errors/__init__.py (can fail at import time, and blocks moving one file without the other)
- **medium** `circular-import` B:app/main/__init__.py->app/main/routes.py->app/main/__init__.py: files of B import each other in a loop: app/main/__init__.py -> app/main/routes.py -> app/main/__init__.py (can fail at import time, and blocks moving one file without the other)
- **low** `transitive-only` A:click: A imports 'click' which only arrives through flask (basis: built-in table of well-known package requirements (no lockfile to confirm))
- **low** `transitive-only` A:werkzeug: A imports 'werkzeug' which only arrives through flask (basis: built-in table of well-known package requirements (no lockfile to confirm))
- **info** `module-coupling` B:(root)->app->(root): folders of B depend on each other in both directions: (root) -> app -> (root) (no single file imports in a loop unless listed as circular-import)
- **info** `module-coupling` B:app->app/api->app: folders of B depend on each other in both directions: app -> app/api -> app (no single file imports in a loop unless listed as circular-import)
- **info** `module-coupling` B:app->app/auth->app: folders of B depend on each other in both directions: app -> app/auth -> app (no single file imports in a loop unless listed as circular-import)
- **info** `module-coupling` B:app->app/errors->app: folders of B depend on each other in both directions: app -> app/errors -> app (no single file imports in a loop unless listed as circular-import)
- **info** `module-coupling` B:app->app/main->app: folders of B depend on each other in both directions: app -> app/main -> app (no single file imports in a loop unless listed as circular-import)

## Shared packages

- flask (python): A direct *; B direct ==3.0.0

## Runtimes and external services

- A: python *
- B: python *
- service Database: B
- service Elasticsearch: B
- service Redis: B
- service SMTP email: B
- service host:api.cognitive.microsofttranslator.com: B
- service host:www.gravatar.com: B

## Limits

- imports are static (index_repo.py): plugins, config-loaded and computed imports are not seen
- Java and Rust imports are not mapped to artifacts, so nothing is called missing for them
- pnpm-lock.yaml is read for names and versions only (no edges)
- a lockfile records what was resolved once; it is not re-resolved here (no network)
