"""The call → JSON: calls.extraction, and the "order" template (Sales order taker).

Revision ID: 0004
Revises: 0003
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("calls", sa.Column("extraction", postgresql.JSONB(), nullable=True))
    op.drop_constraint("template_allowed", "agents", type_="check")
    op.create_check_constraint("template_allowed", "agents",
                               "template in ('booking', 'reminder', 'support', 'order', 'custom')")


def downgrade() -> None:
    op.drop_constraint("template_allowed", "agents", type_="check")
    op.create_check_constraint("template_allowed", "agents",
                               "template in ('booking', 'reminder', 'support', 'custom')")
    op.drop_column("calls", "extraction")
