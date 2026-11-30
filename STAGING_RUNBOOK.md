# KAANIX Cloud staging runbook

This runbook applies only to an isolated staging hostname, PostgreSQL database/user,
service account, environment file and log directory. Stop if any supplied resource belongs
to ERPNext or another application.

## Deployment gate

1. Set `KAANIX_ENV=staging` in `/etc/kaanix-cloud/staging.env`; set the dedicated migration
   database URL only in the administrator shell while migrating. Never source production env.
2. Confirm PostgreSQL 15+ with `SHOW server_version;`, database identity with
   `SELECT current_database(), current_user;`, and that the role is not superuser.
3. From `/opt/kaanix-cloud/cloud`, run `alembic upgrade head` twice and `alembic current`.
   A nonzero result stops deployment. Never stamp a failed migration as successful.
4. Inspect `alembic_version`, all seven business tables, foreign keys, unique constraints,
   JSONB columns, and indexes. Run a transaction that inserts disposable data and rolls back,
   then confirm it is absent.
5. Apply runtime grants from the roles template, switch the service URL to the runtime role,
   enable/start the isolated systemd unit, and verify its effective non-root user and limits.
6. Install only the isolated nginx vhost, issue a valid staging certificate, and verify HTTP
   redirects and `curl --fail https://STAGING_HOST/health` succeeds without `-k`.

## Disposable POS validation order

Keep `KAANIX_SYNC_STAGE=master`. Enroll two disposable companies/devices via Windows
Credential Manager. Test create/update/archive/reactivate for product, customer and vendor,
lost acknowledgment, tenant spoof attempts, cloned SQLite without credentials, restore below
the protected watermark, API restart/downtime, and offline/reconnect. Only then set the one
approved disposable device to `KAANIX_SYNC_STAGE=financial` and run the financial/stock matrix.

Use `python sync_diagnostics.py` for safe local counts. Server diagnostics require the admin
header and expose counts only. Rotate with `POST /api/v1/admin/devices/{uuid}/rotate`, store the
returned secret once on the intended Windows profile, verify the old secret fails, then delete
the obsolete local credential. Revoke failed/replaced devices with the `/revoke` endpoint;
device/company/branch history is retained.

## Backup validation

Create a custom-format logical backup with a protected operator account:
`pg_dump --format=custom --file=kaanix-staging.dump kaanix_staging`. Restore it into a newly
created disposable database using `pg_restore`, run integrity/count/projection checks, then
discard that restore database. A dump that has not passed restore validation is not a proven
backup.
