# Phase 1 — Foundation

## Implemented scaffold
- Django 5.2 project configuration and Django REST Framework.
- MySQL 8.4 connection settings sourced from environment variables.
- Custom user model with unique email address.
- Shared-database tenant and membership models.
- Versioned API health endpoint.
- Docker Compose MySQL development service.

## Phase 1.2 APIs
- `POST /api/v1/auth/token/` — obtain JWT access and refresh tokens (Django username/password authentication).
- `POST /api/v1/auth/token/refresh/` — refresh an access token.
- `GET /api/v1/tenants/` — list the authenticated user's active tenant memberships.
- `POST /api/v1/tenants/register/` — create a tenant and assign the authenticated user as owner.
- `GET /api/v1/tenants/{tenant_id}/` — retrieve a tenant only when the authenticated user has an active membership.
- `GET /api/v1/health/` — API health check.

## Security and tenancy rules
- Every tenant-owned business record must carry a non-null tenant foreign key.
- Resolve tenant access from an authenticated user's active membership; never trust a tenant ID supplied by the browser without checking membership.
- Scope every queryset and write operation to the resolved tenant.
- Use database constraints and service-layer checks to prevent cross-tenant access.
- Posted accounting entries will be immutable; corrections should use reversals, not destructive edits.
- Keep secrets in environment variables; never commit `.env` files or production credentials.

## Phase 1.3 — authorization and CI
- Added reusable `IsTenantAdmin` permission: only active tenant owners and administrators pass; accountants, staff, and viewers do not.
- Added permission tests for owner and accountant roles.
- Added GitHub Actions CI using MySQL 8.4 and Python 3.12. It installs backend dependencies, runs `manage.py check`, and executes tenant API tests on pushes and pull requests to `main`.
- Added the accounts migrations package initializer. Initial migration files still need to be generated and reviewed in a configured Django environment.

## Automated tests
Tenant API tests cover own-tenant access, cross-tenant denial, owner membership on tenant creation, membership list scoping, and role permission behavior. The workflow has been committed but has **not yet been observed running**; do not treat tests as passed until GitHub Actions reports success.

## Next implementation steps
1. Run Django checks and the tenant test suite against MySQL.
2. Generate and review initial migrations for the custom user and tenant apps.
3. Add registration/invitation workflow and password reset; apply `IsTenantAdmin` to tenant administration endpoints.
4. Add tenant scoping to each future business module and test every API boundary.
5. Extend CI with migration drift checks, linting, and dependency/security scanning after the initial migrations are generated.

> This is a development scaffold, not production-ready security certification. Tenant isolation must be enforced and tested at every API and service boundary before deployment. Do not use with production data until migrations, authentication policies, security tests, backups, and deployment hardening are complete.
