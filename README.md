# NEXORA SMM

**Grow Smarter. Manage Better.**

NEXORA SMM is a free-first Flask application for transparent social profile management, genuine campaign planning, service catalogues, manual payment review, a ledger-backed wallet, user support, notifications, and administrator workflows.

The application deliberately does **not** sell fake followers, likes, views, bot engagement, engagement exchange, fake order completion, or fabricated analytics. Social metrics are not invented. A profile URL is not an OAuth connection, and an internal profile review is not a platform verification badge.

## What is implemented

- Responsive public landing page and authenticated workspace, with light/dark preference and a saved English/Bangla locale setting (full Bangla translation is not yet complete).
- Registration, login, logout, Argon2id password hashing, password reset/email-verification tokens, optional SMTP delivery, CSRF protection, login/register throttles, secure cookies, and suspended-account enforcement.
- User dashboard, public social profile records, account review requests, campaign creation/status tracking, manual report entries labelled `user_submitted`, service catalogue, order checkout, wallet ledger, manual deposit requests, support tickets, notifications, account settings, and account deletion requests.
- Administrator dashboard, user search/pagination and status control, user transaction history, audited wallet adjustments, social profile review, service CRUD, campaign review and status control, manual deposit verification, payment instruction configuration, order status/refunds, support replies, website text/settings, maintenance switch, and audit logs.
- PostgreSQL configuration, Flask-Migrate/Alembic, health/readiness endpoints, error pages, pytest tests, Ruff config, Render blueprint, and deployment instructions.

## Important integration boundaries

This repository provides **configuration status and safe profile management**, not complete OAuth callback implementations for TikTok, Meta, Instagram, or YouTube. Adding client credentials alone does not complete an OAuth integration and does not grant API approval. The user dashboard therefore does not show live analytics unless an authorized integration is separately implemented, reviewed, and connected. No synthetic metrics are shown.

bKash, Nagad, and Rocket are handled as **manual payment methods**. An administrator must independently check the transaction in the provider's official channel before pressing Approve. The app does not automatically verify provider transactions. Never approve a deposit based only on a screenshot or user-entered transaction ID.

Email delivery is optional and uses SMTP configured through environment variables. When SMTP is not configured, the app reports that email verification/reset delivery is unavailable instead of claiming that an email was sent.

Logo/favicon uploads and arbitrary attachments are not enabled. Render's local filesystem is not suitable for permanent user files unless a persistent disk or external object storage is configured. Support ticket messages work without attachments.

## Technology

- Python 3.12+
- Flask 3.x, Flask-SQLAlchemy, Flask-Login, Flask-Migrate, Flask-WTF, Flask-Limiter
- PostgreSQL with psycopg 3
- Argon2id password hashing
- Bootstrap 5, custom responsive CSS, vanilla JavaScript
- Gunicorn, pytest, Ruff

SQLite is used only by isolated tests and can be used for a local development run. PostgreSQL is the expected production database.

## Project structure

```text
nexora-smm/
├── app/
│   ├── __init__.py
│   ├── extensions.py
│   ├── forms.py
│   ├── models/
│   ├── routes/
│   ├── services/
│   ├── integrations/
│   ├── templates/
│   └── static/
├── migrations/
│   └── versions/
├── scripts/
├── tests/
├── config.py
├── requirements.txt
├── run.py
├── wsgi.py
├── render.yaml
├── .env.example
├── .gitignore
└── README.md
```

## 1. Download / clone the source

After downloading the project ZIP and extracting it, open a terminal in the `nexora-smm` folder. Or clone your GitHub repository:

```bash
git clone https://github.com/YOUR-USERNAME/nexora-smm.git
cd nexora-smm
```

## 2. Create a virtual environment

Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
```

Linux/macOS:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
```

## 3. Install dependencies

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## 4. Configure environment variables

Copy `.env.example` to `.env` and edit it. Generate a strong secret key, for example:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Set `SECRET_KEY` to the generated value. Keep `APP_ENV=development` locally; set `APP_ENV=production` with PostgreSQL on Render. Do not commit `.env`.

For local development, you may use SQLite by leaving `DATABASE_URL` unset. The app factory has a local SQLite fallback. For production, set `APP_ENV=production` and a PostgreSQL URL such as:

```text
postgresql+psycopg://USER:PASSWORD@HOST:5432/DATABASE
```

## 5. Create / configure the database

Create a PostgreSQL database in your chosen provider, then set `DATABASE_URL`. Apply migrations:

```bash
flask --app wsgi:app db upgrade
```

Seed platform/category/payment-method reference rows:

```bash
flask --app wsgi:app seed-reference-data
```

The bKash, Nagad, and Rocket payment methods are created disabled. An administrator must configure the receiving account/instructions and enable each method before users can submit deposit requests.

## 6. Create the first administrator

There is no hard-coded admin email or password. Create the first administrator interactively:

```bash
flask --app wsgi:app create-admin
```

Enter the email, username, display name, and a strong password at the prompts. The command creates the admin role and wallet. Keep the admin credentials private.

## 7. Run locally

```bash
python run.py
```

Open `http://127.0.0.1:5000`. `run.py` binds to `0.0.0.0` and uses the `PORT` environment variable when available.

Useful endpoints:

- `/healthz` — process health only.
- `/readyz` — checks database connectivity and returns no credentials.
- `/robots.txt` and `/sitemap.xml` — basic search engine files.
- `/privacy`, `/terms`, `/contact` — public information pages.

## 8. Run tests and lint

```bash
pytest
ruff check .
python -m compileall app config.py run.py wsgi.py
```

Review test output before deployment. The initial test suite covers registration/password hashing, sign-in/sign-out, role protection, health/readiness, safe public profile URLs, duplicate payment references, and one-time deposit crediting.

## 9. Push to GitHub

```bash
git init
git add .
git commit -m "Build NEXORA SMM platform"
git branch -M main
git remote add origin https://github.com/YOUR-USERNAME/nexora-smm.git
git push -u origin main
```

Before pushing, verify that `.env`, database dumps, log files, and secret credentials are not staged.

## 10. Deploy through Render

1. Create or open your Render account and connect the GitHub repository.
2. Choose **New → Blueprint** and select this repository so Render reads `render.yaml`, or create a Python web service manually.
3. Configure the PostgreSQL database separately. The included blueprint intentionally does not create or attach a paid database automatically.
4. Set the web service environment variable `DATABASE_URL` to the database's internal connection URL when the web service and database are in the same provider/region.
5. Confirm `SECRET_KEY` has a long random value. The blueprint asks Render to generate one if it does not already exist.
6. Set any optional SMTP or approved OAuth credentials only when you have them.
7. The build command installs dependencies and runs `flask --app wsgi:app db upgrade`. The start command runs Gunicorn bound to `0.0.0.0:$PORT`.
8. After deployment, open `/healthz` and `/readyz`, then create the first administrator using the Render Shell:

```bash
flask --app wsgi:app create-admin
flask --app wsgi:app seed-reference-data
```

If your Render plan does not provide a Shell, run the admin creation command in a secure one-off environment connected to the same database. Never add admin passwords to source code or build logs.

## 11. Configure the site

Sign in as an administrator and configure:

- bKash, Nagad, Rocket account label, instructions, declared fee, and enabled status.
- Genuine services, prices, requirements, availability, and delivery information.
- Contact details, announcement, privacy text, terms text, and maintenance switch (`on` to enable maintenance; blank or `off` to disable).
- User, campaign, payment, service, and support queues.

Only publish payment details that you own or are authorized to receive payments through. Make sure the fee wording reflects the actual provider policy.

## 12. Backups and database retention

Do not rely on a free hosting plan or free database tier for permanent retention. Provider limits, inactivity policies, backup availability, and free-tier terms can change. Check the current provider dashboard and keep independent backups.

With PostgreSQL client tools installed and `DATABASE_URL` set:

```bash
./scripts/backup_postgres.sh
```

Restore a custom-format backup to a database you control (this overwrites matching schema/data when `--clean` is used):

```bash
pg_restore --clean --if-exists --no-owner --dbname="$DATABASE_URL" nexora-smm-YYYYMMDDTHHMMSSZ.dump
```

Store database backups encrypted in a private location, restrict access, and test restoration periodically. Never place backup files in the Git repository.

## 13. Troubleshooting

**`SECRET_KEY must be set`** — set `SECRET_KEY` in `.env` or the Render environment.

**Database connection errors** — check `DATABASE_URL`, PostgreSQL allow-lists/network access, user permissions, and whether migrations have run.

**`relation does not exist`** — run `flask --app wsgi:app db upgrade` against the same database the app uses.

**Email reset/verification does not arrive** — configure SMTP variables, verify sender authorization and TLS settings, and inspect Render logs. Without SMTP, account mail delivery is disabled.

**Payment options are missing** — an administrator must configure and enable payment methods. A pending request never means the wallet has been credited.

**Social analytics says not configured/unavailable** — official OAuth scopes, app review, callback handlers, token storage, and API permissions are not included as turnkey credentials. Do not enter platform passwords or session cookies as a workaround.

**Rate limit is not shared between instances** — configure a shared Redis-compatible `RATELIMIT_STORAGE_URI` for multi-instance deployments. `memory://` is suitable only for a simple single-process deployment.

**Static CSS is stale** — hard refresh the browser or bump the static asset version after a custom deployment.

## Security and operational notes

- Passwords are Argon2id hashed; CSRF protection is global for forms.
- Role checks are performed server-side. User-owned records are filtered by authenticated user ID.
- Financial entries are recorded in a wallet ledger; deposit crediting is guarded by row locks on PostgreSQL and a unique wallet transaction `deposit_id`.
- A manual deposit approval is an administrative attestation. The app cannot independently confirm external payments.
- Admin balance changes require a reason and an audit log entry; negative wallet balances are blocked.
- Use HTTPS in production. Configure a shared limiter store when horizontally scaling.
- Keep dependencies updated and run tests/lint before deploying changes.
- This software is a project foundation and requires a security review, legal review, payment-provider compliance review, and platform API approval before operating a real commercial service.

## Implementation status / honest limitations

The core platform routes and data flows are implemented in source. **This build has not been deployed to GitHub or Render from this environment.** The execution container used to prepare this archive did not have Flask and its extensions preinstalled, and outbound package installation was unavailable, so Flask runtime tests could not be executed here. Python syntax compilation is checked separately where possible. Do not treat a source archive as proof of a successful production deployment.

The following require external configuration or follow-up implementation before being advertised as live: official platform OAuth callback/token flows and analytics fetchers; automated bKash/Nagad/Rocket verification; SMTP delivery configuration; persistent object storage for user uploads; and any third-party advertising account integration. The app explicitly avoids claiming these are live.
