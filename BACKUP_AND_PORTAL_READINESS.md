# KAANIX Restaurant Online: backup and Control Portal readiness

## Backup contract

The web application is PostgreSQL-only.  It does not schedule backups itself.
The deployment scheduler invokes `app.backup_service.scheduled_backup` with the
tenant database URL; that call is a no-op unless `KAANIX_BACKUP_ENABLED=true`.

Required only when configuring object storage:

- `KAANIX_BACKUP_S3_ENDPOINT` (Cloudflare R2, Backblaze B2 S3 endpoint, or another S3-compatible endpoint)
- `KAANIX_BACKUP_S3_BUCKET`
- `KAANIX_BACKUP_S3_ACCESS_KEY`
- `KAANIX_BACKUP_S3_SECRET_KEY`
- optional `KAANIX_BACKUP_S3_REGION` (default `auto`)
- optional `KAANIX_BACKUP_RETENTION_DAYS` (default `30`)
- optional `KAANIX_PG_DUMP` (default `pg_dump`)

Backups are custom-format `pg_dump` files.  The worker uploads with S3 server-side
AES256 encryption, records a SHA-256 checksum and no secret values, and deletes its
temporary local dump regardless of success or failure.  Object lifecycle retention
must be configured on the bucket; restoration is a deliberate administrator/VPS
operation using `pg_restore` into a fresh target database, followed by application
readiness/reconciliation checks.  Do not restore over a running tenant database.

No object-storage credentials are currently supplied, so the application correctly
shows **Not Configured** and automatic backup is disabled.

Cloudflare R2 is a good initial fit because it is S3-compatible and has no egress
fees; its current free allowance and prices must be confirmed from the official
pricing page before activation.  Backblaze B2 S3-compatible storage is a viable
alternative.  No provider account, bucket, key, or scheduled job was created here.

## Control Portal deployment contract

The provisioner must identify the package manifest product family as
`RESTAURANT_ONLINE`, not inspect ORM names.  It must create the isolated PostgreSQL
database, create separate migration and runtime roles, set the required environment,
run `alembic upgrade head`, then run:

```text
flask --app app:create_app bootstrap-admin
```

The current Docker entrypoint is Gunicorn on port 8000:

```text
gunicorn --workers 2 --threads 2 --timeout 120 --bind 0.0.0.0:8000 app.web_app:create_web_app()
```

The portal must wait for `GET /health/ready` HTTP 200 before DNS/Nginx/SSL activation.
Required application environment values are `KAANIX_ENV`,
`KAANIX_CLOUD_DATABASE_URL` (PostgreSQL URL only), `KAANIX_WEB_SESSION_SECRET`, and
the existing bootstrap-owner variables consumed by `bootstrap-admin`.
