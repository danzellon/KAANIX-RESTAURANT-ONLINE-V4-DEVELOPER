"""Build a deterministic Control Portal source release after strict validation."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parent
EXCLUDED_PARTS = {
    "__pycache__", ".git", ".pytest_cache", ".testdeps", ".test-run",
    ".verification", ".verify-venv", "uploads", "backups",
}
EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".db", ".sqlite", ".log", ".backup", ".key", ".pem"}
REQUIRED = {
    "release-manifest.json", "Dockerfile", "compose.yaml", "alembic.ini",
    "app/web_app.py", "app/web/templates/base.html",
    "app/web/templates/dine_order_acceptance.html",
    "app/web/static/theme.css", "app/web/static/dashboard.css", "app/web/static/sidebar.css",
    "app/web/static/pos-sw.js",
    "migrations/versions/0049_waiter_delivery_orders.py",
    "migrations/versions/0050_delivery_fulfillment_cod.py",
    "migrations/versions/0051_restaurant_line_discounts.py",
}


def release_files():
    for path in sorted(ROOT.rglob("*"), key=lambda p: p.relative_to(ROOT).as_posix()):
        relative = path.relative_to(ROOT)
        if not path.is_file() or any(part in EXCLUDED_PARTS for part in relative.parts):
            continue
        if path.suffix.lower() in EXCLUDED_SUFFIXES or path.name == ".env" or (path.suffix.lower()==".zip" and path.name.startswith("release-")):
            continue
        yield path, relative.as_posix()


def main():
    manifest = json.loads((ROOT / "release-manifest.json").read_text(encoding="utf-8"))
    version = str(manifest.get("release_version") or "").strip()
    if not version:
        raise SystemExit("release_version is required")
    present = {name for _, name in release_files()}
    missing = sorted(REQUIRED - present)
    if missing:
        raise SystemExit("Missing release files: " + ", ".join(missing))
    release_py = (ROOT / "app/release.py").read_text(encoding="utf-8")
    sw = (ROOT / "app/web/static/pos-sw.js").read_text(encoding="utf-8")
    token = version.replace(".", "-")
    if version not in release_py or token not in sw:
        raise SystemExit("Release and service-worker cache versions do not match the manifest")
    output = ROOT / f"release-{version}.zip"
    epoch = (2026, 1, 1, 0, 0, 0)
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path, name in release_files():
            info = zipfile.ZipInfo(name, epoch)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, path.read_bytes())
    digest = hashlib.sha256(output.read_bytes()).hexdigest().upper()
    print(json.dumps({"path": str(output), "sha256": digest, "files": len(present)}, indent=2))


if __name__ == "__main__":
    main()
