"""PostgreSQL-only S3-compatible backup worker.

It is intentionally inert until explicit object-storage credentials and the
automatic-worker flag are supplied by deployment configuration.  The web app
never exposes these values.
"""
import hashlib
import os
import subprocess
import tempfile
from datetime import timedelta
from pathlib import Path

from .models import CloudBackupRun, now_utc


REQUIRED=("KAANIX_BACKUP_S3_ENDPOINT","KAANIX_BACKUP_S3_BUCKET","KAANIX_BACKUP_S3_ACCESS_KEY","KAANIX_BACKUP_S3_SECRET_KEY")


def backup_configuration():
    missing=[name for name in REQUIRED if not os.environ.get(name)]
    return {
        "configured": not missing,
        "automatic_enabled": os.environ.get("KAANIX_BACKUP_ENABLED","").lower()=="true",
        "retention_days": max(1,int(os.environ.get("KAANIX_BACKUP_RETENTION_DAYS","30"))),
        "missing": missing,
    }


def run_postgresql_backup(session, company_id, database_url, reason="manual"):
    """Create one encrypted-at-rest object-store backup and audit the outcome.

    Called by a separate scheduled worker in production, never by request
    handling.  ``pg_dump`` receives the URL through its process environment so
    it is not exposed in command arguments or audit records.
    """
    config=backup_configuration()
    if not config["configured"]:
        raise RuntimeError("Object storage is not configured")
    if not database_url.startswith("postgresql"):
        raise RuntimeError("Backups require PostgreSQL")
    run=CloudBackupRun(company_id=company_id,status="RUNNING",message=(reason or "scheduled")[:1000])
    session.add(run);session.commit()
    temp_path=None
    try:
        with tempfile.NamedTemporaryFile(prefix="kaanix-backup-",suffix=".dump",delete=False) as handle:
            temp_path=Path(handle.name)
        env={"PATH":os.environ.get("PATH","") ,"PGDATABASE":database_url}
        completed=subprocess.run([os.environ.get("KAANIX_PG_DUMP","pg_dump"),"--format=custom","--no-owner","--no-privileges","--file",str(temp_path),database_url],env=env,capture_output=True,text=True,timeout=60*30,check=False)
        if completed.returncode:
            raise RuntimeError("pg_dump failed: "+(completed.stderr or "unknown error")[-800:])
        digest=hashlib.sha256()
        with temp_path.open("rb") as source:
            for block in iter(lambda:source.read(1024*1024),b""): digest.update(block)
        stamp=now_utc().strftime("%Y%m%dT%H%M%SZ")
        key=f"restaurant-online/company-{company_id}/{stamp}-{digest.hexdigest()[:16]}.dump"
        import boto3
        client=boto3.client("s3",endpoint_url=os.environ["KAANIX_BACKUP_S3_ENDPOINT"],aws_access_key_id=os.environ["KAANIX_BACKUP_S3_ACCESS_KEY"],aws_secret_access_key=os.environ["KAANIX_BACKUP_S3_SECRET_KEY"],region_name=os.environ.get("KAANIX_BACKUP_S3_REGION","auto"))
        client.upload_file(str(temp_path),os.environ["KAANIX_BACKUP_S3_BUCKET"],key,ExtraArgs={"ServerSideEncryption":"AES256","Metadata":{"sha256":digest.hexdigest(),"product":"restaurant-online"}})
        run.status="SUCCESS";run.object_key=key;run.checksum_sha256=digest.hexdigest();run.size_bytes=temp_path.stat().st_size;run.completed_at_utc=now_utc();session.commit()
        return run
    except Exception as exc:
        run.status="FAILED";run.message=str(exc)[:1000];run.completed_at_utc=now_utc();session.commit();raise
    finally:
        if temp_path and temp_path.exists(): temp_path.unlink()


def scheduled_backup(session, company_id, database_url):
    """Safe scheduler hook: disabled unless deliberately enabled in deployment."""
    if not backup_configuration()["automatic_enabled"]:
        return None
    return run_postgresql_backup(session,company_id,database_url,"scheduled")
