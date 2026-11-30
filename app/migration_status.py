"""Strict Alembic revision discovery for application readiness checks."""

from functools import lru_cache
from pathlib import Path
import sys

from alembic.config import Config
from alembic.script import ScriptDirectory


@lru_cache(maxsize=1)
def current_alembic_head():
    """Return the sole migration head shipped with this application build."""
    cloud_root = Path(__file__).resolve().parents[1]
    cloud_root_text = str(cloud_root)
    if cloud_root_text not in sys.path:
        # Historical migrations import the package as ``app`` because Alembic
        # normally runs with the cloud directory on sys.path.
        sys.path.insert(0, cloud_root_text)
    configuration = Config(str(cloud_root / "alembic.ini"))
    configuration.set_main_option("script_location", str(cloud_root / "migrations"))
    heads = ScriptDirectory.from_config(configuration).get_heads()
    if len(heads) != 1:
        raise RuntimeError(f"Expected exactly one Alembic head, found {len(heads)}")
    return heads[0]
