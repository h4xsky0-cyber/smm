# NEXORA SMM — build verification report

Verification was performed in the project-generation container on 2026-12-30.

## Checks that ran

| Check | Result | Details |
|---|---|---|
| Python AST parsing | PASS | 22 Python source files parsed successfully. |
| Python bytecode compilation | PASS | `python -m compileall -q .` completed. |
| Jinja template parsing | PASS | All 36 HTML templates loaded through the Jinja filesystem loader. |
| Render Blueprint YAML parsing | PASS | `render.yaml` parsed as YAML; web service and `/healthz` health-check settings were checked. |
| Template endpoint references | PASS | 56 blueprint route endpoints were discovered; all 91 template `url_for()` references matched a route endpoint or Flask's `static` endpoint. |

## Checks that could not run

| Check | Result | Reason |
|---|---|---|
| `pytest` runtime suite | BLOCKED | The container does not have Flask installed (`ModuleNotFoundError: No module named 'flask'`). The package installation attempt failed because outbound package-index DNS/network access was unavailable. |
| Ruff lint | NOT RUN | The `ruff` executable is not installed in the container. It is listed in `requirements.txt` and configured in `pyproject.toml`. |
| Live PostgreSQL migration/runtime validation | NOT RUN | No PostgreSQL service or database credentials were supplied. |
| Browser/mobile interaction QA | NOT RUN | No browser session or deployed instance was available in this build environment. |
| GitHub push / Render deployment | NOT PERFORMED | No repository credentials, Render account access, or deployment authorization were supplied. |

## Important implementation boundaries

- OAuth callback handlers, long-lived token storage, official API fetchers, and verified platform analytics are not implemented. The UI reports these integrations as unavailable/not configured rather than showing synthetic data.
- bKash, Nagad, and Rocket are manual payment workflows. A human administrator must verify an actual provider transaction before approving a wallet credit.
- SMTP must be configured for email delivery. No email is claimed to have been sent without a successful send attempt.
- Persistent object storage and ticket attachments are not implemented. No permanent upload storage is claimed.
- The saved Bangla locale preference is present, but a complete translation of every page is not included.

This report records only checks that actually ran. Passing static checks do not establish that the application is production-ready or successfully deployed. Install dependencies, run `pytest` and `ruff check .`, connect a test PostgreSQL database, and perform end-to-end security and browser QA before a real launch.

## Follow-up ORM relationship fix

- Fixed `User.deposits` by explicitly setting `foreign_keys="Deposit.user_id"`.
- Confirmed the inverse `Deposit.user` relationship already specifies `foreign_keys=[user_id]` and retains `back_populates="deposits"`.
- Added a mapper-configuration regression test to `tests/test_app.py`.
- `python -m compileall -q app tests`: PASS after the change.
- Runtime pytest and SQLAlchemy mapper configuration could not be executed in this environment because Flask/SQLAlchemy dependencies are not installed and package installation is unavailable. Do not treat the fix as runtime-verified until CI/Render runs the test suite.
- No database schema or migration changes were made; existing database records are not touched by this code change.
- GitHub commit/push and Render deployment were not performed from this environment.
