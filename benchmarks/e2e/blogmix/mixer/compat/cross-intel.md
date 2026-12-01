# Cross-repository comparison

Apps: A, B

## Frameworks per layer

- auth: Flask-Login (B); PyJWT (B)
- cache: Redis (B)
- database: SQLite (A)
- orm: SQLAlchemy (B)
- queue: RQ (B)
- templating: Jinja2 (B)
- test: pytest (A)
- web: Flask (A, B)

## Architecture differences

- data_access: A=raw-sql; B=orm
- auth: A=['password-hashing', 'session-cookie']; B=['basic', 'jwt', 'password-hashing', 'session-cookie']

## Endpoints in more than one source

- GET `/` in A, B: auth differs: A=none-detected, B=required
- GET `/auth/login` in A, B: auth differs: A=none-detected, B=in-handler-check
- GET `/auth/logout` in A, B
- GET `/auth/register` in A, B: auth differs: A=none-detected, B=in-handler-check
- POST `/auth/login` in A, B: auth differs: A=none-detected, B=in-handler-check
- POST `/auth/register` in A, B: auth differs: A=none-detected, B=in-handler-check

## Entities in more than one source

- post in A, B: no field-level differences found
- user in A, B: no field-level differences found

## Collisions


## Duplicated functionality across sources

- none found
