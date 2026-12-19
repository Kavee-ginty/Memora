"""Add transactional review auditing.

Revision ID: 20261220_0017
Revises: 20261219_0016
"""

from pathlib import Path

from alembic import op

revision = "20261220_0017"
down_revision = "20261219_0016"
branch_labels = None
depends_on = None


def _run_script(name: str) -> None:
    sql = Path(__file__).with_name(name).read_text(encoding="utf-8")
    op.get_bind().connection.driver_connection.execute(sql, prepare=False)


def upgrade() -> None:
    _run_script("20261220_0017_review_audit.up.sql")


def downgrade() -> None:
    _run_script("20261220_0017_review_audit.down.sql")
