# Cross-repository comparison

Apps: A, B

## Frameworks per layer

- auth: bcrypt (B); express-session (A); jsonwebtoken (B)
- orm: Prisma (B)
- test: Jest (B)
- web: Express (B)

## Architecture differences

- auth: A=['session-cookie']; B=['jwt', 'password-hashing']

## Endpoints in more than one source

- GET `/` in A, B (cross-language)

## Entities in more than one source


## Collisions


## Duplicated functionality across sources

- none found
