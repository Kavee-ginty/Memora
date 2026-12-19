"""Add worker-only AI cost reservations.

Revision ID: 20261219_0016
Revises: 20261111_0015
"""

from pathlib import Path

from alembic import op

revision = "20261219_0016"
down_revision = "20261111_0015"
branch_labels = None
depends_on = None


def _run_script(name: str) -> None:
    sql = Path(__file__).with_name(name).read_text(encoding="utf-8")
    op.get_bind().connection.driver_connection.execute(sql, prepare=False)


def upgrade() -> None:
    _run_script("20261219_0016_ai_budget.up.sql")


def downgrade() -> None:
    _run_script("20261219_0016_ai_budget.down.sql")
