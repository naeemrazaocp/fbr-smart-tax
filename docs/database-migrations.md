# Database Migration Policy

## Current repository state

The application currently has no committed initial Django schema migrations for the custom accounts, tenants, and accounting apps. The CI workflow creates temporary migrations during its test job so it can build an isolated test database. Those generated files are not persisted in the repository and must not be treated as production deployment migrations.

**Do not deploy this revision to a production database until the generated migration files have been reviewed, committed, and successfully applied to a clean database.**

## Generate and review migrations on Windows PowerShell

Run these commands from the repository root. Docker Compose must already have started the MySQL 8.4 service with `docker compose up -d mysql`.

```powershell
cd backend

python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt

$env:DJANGO_SECRET_KEY = "local-development-only-change-this"
$env:DJANGO_DEBUG = "true"
$env:DJANGO_ALLOWED_HOSTS = "localhost,127.0.0.1"
$env:MYSQL_DATABASE = "fbr_smart_tax"
$env:MYSQL_USER = "fbr_app"
$env:MYSQL_PASSWORD = "SET_THE_SAME_PASSWORD_AS_ROOT_DOT_ENV"
$env:MYSQL_HOST = "127.0.0.1"
$env:MYSQL_PORT = "3306"

python manage.py check
python manage.py makemigrations accounts tenants accounting
python manage.py makemigrations --check --dry-run
python manage.py migrate --plan
```

Replace the MySQL password placeholder with the exact `MYSQL_PASSWORD` value used by the root `.env` file. Do not commit credentials or a populated `.env` file.

Inspect every generated migration before applying it. Confirm that foreign-key dependencies, constraints, indexes, and the custom user model are correct. Then apply to the local development database and run the test suite:

```powershell
python manage.py migrate
python manage.py test
```

## Commit migrations

From the backend directory:

```powershell
git add apps/accounts/migrations apps/tenants/migrations apps/accounting/migrations
git commit -m "Add initial Django database migrations"
git push origin main
```

After the push, confirm that GitHub Actions completes successfully. The CI workflow should then use the committed migration files; do not rely on generating fresh schema migrations during a production deployment.

## Production deployment rule

For production, take a verified database backup first, deploy the reviewed code and migration files, and run `python manage.py migrate --noinput` as a controlled release step. Never run `makemigrations` automatically on a production server. Test the migration sequence against a staging copy of the production database before release.
