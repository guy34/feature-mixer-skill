# BlogMix

Members post, edit their own posts and follow each other; everyone can read every post.
Built by Feature Mixer from Flaskr (accounts and posts, BSD-3-Clause) and Microblog (follows, MIT): see NOTICE.

## Run

```bash
pip install -e .
export BLOGMIX_SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
flask --app blogmix init-db     # a new, empty database (drops existing tables)
flask --app blogmix run
```

## Configuration

| setting | where | meaning |
| --- | --- | --- |
| `BLOGMIX_SECRET_KEY` | environment (or `SECRET_KEY` in `instance/config.py`) | signs the session cookie; the app refuses to start without one |
| `DATABASE` | `instance/config.py` | SQLite file, default `instance/blogmix.sqlite` |

## Upgrading a V1 database

`blogmix/migrations/0001_follows.up.sql` adds the follows table without touching users or posts;
`0001_follows.down.sql` removes it again. Back up the database file first.

## Tests

```bash
python3 -m unittest discover -s tests -t .
```

`tests/test_accounts_posts.py` and `tests/test_social.py` test behaviour; `tests/test_fm_routes.py` (generated
by Feature Mixer's gen_tests.py) checks that every route keeps its method and its login boundary.
