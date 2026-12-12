# Frontend and API integration checklist

This checklist verifies the Phase 1.7 dashboard against the Django API. Use a disposable development database and test email addresses only.

## 1. Start services

1. Copy the root .env.example to .env.
2. Set local database passwords. Do not use production credentials.
3. Start MySQL with: docker compose up -d mysql.
4. In a terminal, start Django:

   cd backend
   .venv\Scripts\Activate.ps1
   python manage.py makemigrations accounts tenants
   python manage.py migrate
   python manage.py runserver

5. In another terminal, start React:

   cd frontend
   npm install
   npm run dev

6. Open http://localhost:5173. Django's default CORS allowlist includes this origin. If the frontend uses another host/port, add its exact origin to CORS_ALLOWED_ORIGINS in the root .env, then restart Django.

## 2. Authentication checks

- Register a new user with a unique email and a valid password.
- Confirm registration signs in and opens the workspace dashboard.
- Sign out and sign back in with the same email/password.
- Refresh the browser tab and confirm the tab-scoped session remains active.
- Leave the tab open until the access token expires; make an API request and confirm the refresh token obtains a new access token.
- Use an invalid or expired refresh token in a disposable test session and confirm the app returns to the sign-in screen.

## 3. Workspace checks

- Create a workspace with a unique slug.
- Confirm the creator appears with the Owner role.
- Create a second workspace and switch between workspaces.
- Confirm each workspace shows only its own members and invitations.

## 4. Membership and invitation checks

- As Owner, invite a test email as Staff, Accountant, Viewer, and Administrator.
- Confirm the invitation email contains the configured frontend URL and token.
- Open the invitation link in a separate browser session, register/sign in with the invited email, and accept the invitation.
- Confirm the invited user sees the new workspace and correct role.
- Confirm a different signed-in email cannot accept the invitation.
- Confirm an expired, revoked, or previously accepted invitation cannot be reused.
- As Administrator, confirm you can invite/manage permitted non-admin members but cannot grant Administrator access.
- Confirm an Administrator cannot change another Administrator's role or status.
- Confirm the Owner membership cannot be deactivated or edited from the member screen.

## 5. Production-readiness reminders

- Run npm run build in frontend/ and verify the GitHub Actions frontend-build job.
- Verify Django CI and backend test jobs pass on the latest commit.
- Generate and commit reviewed Django migrations; CI currently generates initial migrations dynamically.
- Configure real SMTP credentials outside Git.
- Configure HTTPS, production CORS origins, secure secrets, backups, monitoring, API throttling, and a tested deployment process.
- Add explicit email verification before relying on email-address matching as proof of account ownership.
- Move invitation/password-reset email delivery to a durable background queue for production.

Do not test with real taxpayer information or production FBR credentials until the security, accounting, legal, and integration reviews are complete.
