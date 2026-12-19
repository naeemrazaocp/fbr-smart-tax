# Security hardening and pre-production review

**Status:** Engineering review checklist; not a production security certification.

This document records controls visible in the current repository and the additional work required before real business or tax data is used.

## Controls currently present

- Tenant-scoped API routes use UUID tenant identifiers and membership-based permission checks.
- Tenant membership checks require an active membership and an active tenant for the shared inventory, purchasing, sales, treasury, and accounting permission classes.
- Accounting querysets shown in the API layer are filtered by the active tenant.
- Journal posting checks draft status, open fiscal year and period, minimum line count, tenant ownership and posting eligibility of accounts, and equal positive debit and credit totals.
- Passwords are validated through Django's configured password validators.
- Password-reset responses do not disclose whether an email address is registered.
- Tenant invitations store a SHA-256 digest of the random invitation token rather than the raw token.
- The local MySQL service is bound to loopback (127.0.0.1), rather than all network interfaces.

## Required before production

### 1. Secret and environment validation
- Refuse to start a production configuration with the development fallback secret key or placeholder database credentials.
- Require a strong, unique Django secret key and production-specific allowed hosts, CORS origins, and email configuration.
- Keep all secrets outside Git and rotate any credential that may have been exposed.
- Add a documented production environment template that contains placeholders only.

### 2. Authentication and abuse protection
- Add rate limits to registration, token issuance, password-reset requests, and invitation endpoints.
- Review JWT access/refresh lifetimes, refresh rotation, blacklist/revocation, and token storage strategy.
- Add monitoring for repeated failed logins and suspicious password-reset activity.
- Confirm email verification and account recovery requirements before enabling public registration.

### 3. Audit integrity
- The current model-level save/delete overrides do not prevent every possible mutation path, such as QuerySet.update(), QuerySet.delete(), direct SQL, or privileged database access.
- Define a tamper-evident audit design appropriate to the deployment, such as restricted database roles plus append-only database controls and independently protected backups or external audit export.
- Add tests for unauthorized changes and document the limits of the selected design.

### 4. Tenant and role authorization
- Maintain automated cross-tenant access tests for every module and every read, create, update, delete, export, and workflow action.
- Test inactive memberships, inactive tenants, and each role against each write operation.
- Review any future background tasks and integrations to ensure tenant context is explicit and cannot be inferred from untrusted input.

### 5. Accounting integrity
- Keep posted journal entries immutable through every API and service path.
- Ensure model/service validation and database constraints protect tenant consistency between journal entries, fiscal years, periods, accounts, and journal lines.
- Test concurrent posting, duplicate entry numbers, period closing, reversal, and correction workflows against MySQL.
- Reconcile trial balance and financial statements against independently prepared test cases.

### 6. Operations and data protection
- Configure TLS, secure cookies, trusted proxy settings, database least privilege, backup encryption, retention, and tested restore procedures.
- Add structured application logs, error monitoring, dependency vulnerability scanning, and an incident-response procedure.
- Run security testing against the deployed configuration, not only Django's development server or CI.
- Complete a privacy and statutory review before processing personal, financial, or FBR-related production data.

## Verification boundary

A passing GitHub Actions run demonstrates that the automated checks in that workflow passed in its CI environment. It does not establish Windows compatibility, penetration-test results, production deployment security, FBR certification, or legal/statutory compliance.

Do not use real customer, tax, identity, or banking data until the required production controls have been implemented and independently reviewed.
