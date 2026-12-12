# Phase 1 — Foundation

## Included in this initial scaffold
- Django 5.2 project configuration and Django REST Framework.
- MySQL 8.4 connection settings sourced from environment variables.
- Custom user model with unique email address.
- Shared-database tenant and membership models.
- Versioned API health endpoint.
- Docker Compose MySQL development service.

## Security and tenancy rules
- Every tenant-owned business record must carry a non-null tenant foreign key.
- Resolve the active tenant from an authenticated user's active membership; never trust a tenant ID supplied by the browser without checking membership.
- Scope every queryset and write operation to the resolved tenant.
- Use database constraints and service-layer checks to prevent cross-tenant access.
- Posted accounting entries will be immutable; corrections should use reversals, not destructive edits.
- Keep secrets in environment variables; never commit `.env` files or production credentials.

## Next implementation steps
1. Add automated tests for membership and tenant isolation.
2. Add tenant-selection and authentication APIs with role-based permissions.
3. Generate and review initial migrations after confirming the MySQL development environment.
4. Add CI checks, linting, and dependency/security scanning.

> This is a starting scaffold, not a production-ready security certification. Tenant isolation must be enforced and tested at every API and service boundary before deployment.
