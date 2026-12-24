"""phase4 delay classifications

Revision ID: 0004_phase4
Revises: 0003_phase3
Create Date: 2026-12-23 19:25:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_phase4"
down_revision: Union[str, None] = "0003_phase3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    delay_enum = sa.Enum(
        "RESTAURANT_PREPARATION_DELAY",
        "NO_RIDER_AVAILABLE",
        "RIDER_PICKUP_DELAY",
        "DELIVERY_DELAY",
        "UNKNOWN",
        name="delay_reason",
        native_enum=False,
    )
    op.create_table(
        "delay_classifications",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("order_id", sa.String(length=36), nullable=False),
        sa.Column("reason", delay_enum, nullable=False),
        sa.Column("details", sa.Text(), nullable=True),
        sa.Column("classified_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_delay_classifications_order_id", "delay_classifications", ["order_id"], unique=False)
    op.create_index("ix_delay_classifications_reason", "delay_classifications", ["reason"], unique=False)


def downgrade() -> None:
    op.drop_table("delay_classifications")
