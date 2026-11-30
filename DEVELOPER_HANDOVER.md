# KAANIX Restaurant Online V4 — Windows Developer Handover

This folder was prepared exclusively from `KAANIX-RESTAURANT-ONLINE-V4.zip`. The application, UI, business logic, and migrations are unchanged. The added PowerShell scripts provide an isolated local SQLite database for development only. Production remains PostgreSQL-only as declared by `release-manifest.json`.

## Prerequisites

- Windows 10 or 11
- 64-bit Python 3.11, 3.12, or 3.13 installed with the `py` launcher (Python 3.12 is recommended)
- VS Code with the Python extension
- PowerShell 5.1 or newer

## First-time setup

Open PowerShell in this folder and run:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\setup-local.ps1 -AdminPassword 'YOUR-LOCAL-PASSWORD'
```

The password must contain at least 12 characters, including uppercase, lowercase, and a number. It is used only to hash the local administrator password and is not saved in a script or environment file.

Local login:

- Email: `developer.owner@local.test`
- Username: `developer.owner`
- Password: the value supplied to `-AdminPassword`

## Daily startup

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\start-local.ps1
```

Open `http://127.0.0.1:5058/login`. Stop the server with `Ctrl+C`.

## VS Code

Open this folder in VS Code and select `.venv\Scripts\python.exe` as the Python interpreter. The local database is `.local-dev\kaanix-restaurant-v4-dev.db`; it is deliberately excluded from Git and handover packages.

## Main code locations

- `app/web_app.py` — Flask application, authentication, dashboard, Quick Sale, and route registration.
- `app/connected_restaurant.py` — connected Restaurant orders, Dine-In, Delivery, KDS, settlement, and refunds.
- `app/cloud_pos.py` — Quick Sale validation and posting logic.
- `app/models.py` — SQLAlchemy data models.
- `app/permissions.py` — roles and server-side permission rules.
- `app/web/templates/pos.html` — unified New Order / POS interface.
- `app/web/templates/dine_order_acceptance.html` — Dine-In order and settlement interface.
- `app/web/templates/connected_kds.html` and `connected_kds_board.html` — Kitchen KDS views.
- `app/web/templates/base.html` — shared navigation and page shell.
- `app/web/static/dashboard.css` — primary responsive application styling.
- `app/web/static/ui-controls.js` — shared popup and control behavior.
- `app/web/static/offline-pos.js` and `offline-shell.js` — offline Quick Sale behavior.
- `migrations/versions/` — immutable Alembic migration history through `0051_restaurant_line_discounts`.
- `tests/` — focused application and release-contract regression tests.

## Database and migrations

The setup script runs every migration through revision `0051_restaurant_line_discounts`, then invokes the existing `bootstrap-admin` command. Re-running setup is non-destructive and keeps the existing local database and owner account.

For a new disposable local database, stop the application, move `.local-dev` somewhere safe, and rerun setup. Never use this procedure against a production or client database.

## Local-development boundaries

- Port: `5058`
- Bind address: `127.0.0.1` only
- Environment: `development`
- No VPS, Control Portal, or live-client connection is configured.
- Do not commit `.venv`, `.local-dev`, `.env`, uploads, backups, caches, or credentials.

