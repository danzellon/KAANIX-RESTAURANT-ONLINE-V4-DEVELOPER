"""Administrator-only backup status.  Credentials remain environment-only."""
from flask import abort, g, render_template
from sqlalchemy import inspect, select

from .backup_service import backup_configuration
from .models import CloudBackupRun


def register_backup_routes(app,db,login_required):
    @app.get("/settings/backups")
    @login_required
    def backups_admin():
        if g.web_user.role not in {"OWNER","ADMIN"}: abort(403)
        runs=db().scalars(select(CloudBackupRun).where(CloudBackupRun.company_id==g.web_user.company_id).order_by(CloudBackupRun.started_at_utc.desc()).limit(30)).all() if inspect(db().get_bind()).has_table("cloud_backup_runs") else []
        return render_template("backups_admin.html",config=backup_configuration(),runs=runs)
