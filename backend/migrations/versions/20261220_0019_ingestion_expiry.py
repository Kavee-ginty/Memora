"""Enforce update expiry at extraction read and write boundaries."""

from pathlib import Path

from alembic import op

revision = "20261220_0019"
down_revision = "20261220_0018"
branch_labels = None
depends_on = None


def _run_script(name: str) -> None:
    sql = Path(__file__).with_name(name).read_text(encoding="utf-8")
    if op.get_context().as_sql:
        op.execute(sql)
    else:
        op.get_bind().connection.driver_connection.execute(sql, prepare=False)


def upgrade() -> None:
    _run_script("20261220_0019_ingestion_expiry.up.sql")


def downgrade() -> None:
    _run_script("20261220_0019_ingestion_expiry.down.sql")
