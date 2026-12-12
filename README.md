# FBR Smart Tax ERP

**By OraSoft Technologies** — a Pakistan-focused, multi-tenant SaaS accounting and tax ERP.

## Technology baseline
- Backend: Python 3.12+ / Django 5.2 / Django REST Framework
- Frontend: React + TypeScript (planned)
- Database: MySQL 8.4 LTS
- Background processing: Celery + Redis (planned)
- Deployment: Docker on a cloud VPS

## Repository structure

```text
backend/
  apps/
    accounts/       # User registration, email login, password reset
    tenants/        # Tenant and membership models
  config/           # Django settings and entrypoints
  manage.py
  requirements.txt
docs/
  phase-1-foundation.md
docker-compose.yml  # MySQL development service
```

## Start the database
1. Copy `.env.example` to `.env` at the repository root.
2. Replace `MYSQL_PASSWORD` and `MYSQL_ROOT_PASSWORD` with strong local development passwords.
3. Run `docker compose up -d mysql`.

## Set up the backend

```bash
cd backend
python -m venv .venv
# Windows PowerShell: .venv\\Scripts\\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python manage.py check
python manage.py makemigrations accounts tenants
python manage.py migrate
python manage.py runserver
```

## Authentication API

All authentication routes are under `/api/v1/auth/`:
- `POST register/` — create an account with username, email, and password.
- `POST token/` — obtain JWT tokens using email and password.
- `POST token/refresh/` — refresh an access token.
- `POST password-reset/` — request a reset email; response does not disclose whether the account exists.
- `POST password-reset/confirm/` — confirm with `uid`, `token`, and `new_password`.

For local development, password-reset emails are printed to the console. Configure SMTP environment variables before enabling password reset in a deployed environment.

Tenant endpoints are under `/api/v1/tenants/`:
- `GET /{tenant_id}/members/` — list tenant members (Owner/Admin).
- `POST /{tenant_id}/members/` — add an already-registered user by email with a role (Owner/Admin; only Owner can grant Admin).
- `PATCH /{tenant_id}/members/{membership_id}/` — change a member's role or active status (Owner/Admin, with role boundaries).

Member removal is implemented as deactivation to preserve membership history. The member-management API does not support creating Owner memberships or transferring ownership. - `POST /{tenant_id}/invitations/` — send an invitation to an email address (Owner/Admin; only Owner can invite an Admin).
- `GET /{tenant_id}/invitations/` — list invitation records for the tenant (Owner/Admin).
- `POST /invitations/accept/` — accept an invitation while authenticated as the invited email address.

Invitation tokens are random, stored only as SHA-256 digests, expire after seven days, and are single-use. A newly issued invitation to the same address revokes its previous pending invitation. The invitation email link is built from `TENANT_INVITATION_FRONTEND_URL`; the frontend must provide an accept-invitation page that signs the recipient in and submits the token to the API. SMTP must be configured for deployed email delivery.

GitHub Actions runs Django checks and automated tests on pushes and pull requests to `main`.

## Important
This repository is at the foundation stage. Tenant isolation, authentication APIs, accounting rules, FBR integration, automated tests, and production deployment hardening are still in progress. Do not use this scaffold with production data until those controls have been implemented and tested.
