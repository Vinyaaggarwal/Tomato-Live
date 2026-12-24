"""phase3 dispatch offers and assignments

Revision ID: 0003_phase3
Revises: 0002_phase2
Create Date: 2026-12-23 19:20:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_phase3"
down_revision: Union[str, None] = "0002_phase2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    offer_status_enum = sa.Enum(
        "PENDING", "ACCEPTED", "REJECTED", "EXPIRED", "CANCELLED",
        name="offer_status",
        native_enum=False,
    )
    job_status_enum = sa.Enum(
        "PENDING", "OFFERED", "ASSIGNED", "FAILED", "CANCELLED",
        name="dispatch_job_status",
        native_enum=False,
    )

    op.create_table(
        "rider_offers",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("order_id", sa.String(length=36), nullable=False),
        sa.Column("rider_id", sa.String(length=36), nullable=False),
        sa.Column("status", offer_status_enum, nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["rider_id"], ["riders.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_rider_offers_order_id", "rider_offers", ["order_id"], unique=False)
    op.create_index("ix_rider_offers_rider_id", "rider_offers", ["rider_id"], unique=False)
    op.create_index("ix_rider_offers_status", "rider_offers", ["status"], unique=False)
    op.create_index("ix_rider_offers_expires_at", "rider_offers", ["expires_at"], unique=False)

    op.create_table(
        "assignments",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("order_id", sa.String(length=36), nullable=False),
        sa.Column("rider_id", sa.String(length=36), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="ACTIVE"),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["rider_id"], ["riders.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("order_id"),
    )
    op.create_index("ix_assignments_order_id", "assignments", ["order_id"], unique=True)
    op.create_index("ix_assignments_rider_id", "assignments", ["rider_id"], unique=False)
    op.create_index("ix_assignments_status", "assignments", ["status"], unique=False)

    op.create_table(
        "dispatch_jobs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("order_id", sa.String(length=36), nullable=False),
        sa.Column("status", job_status_enum, nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("order_id"),
    )
    op.create_index("ix_dispatch_jobs_order_id", "dispatch_jobs", ["order_id"], unique=True)
    op.create_index("ix_dispatch_jobs_status", "dispatch_jobs", ["status"], unique=False)
    op.create_index("ix_dispatch_jobs_next_retry_at", "dispatch_jobs", ["next_retry_at"], unique=False)


def downgrade() -> None:
    op.drop_table("dispatch_jobs")
    op.drop_table("assignments")
    op.drop_table("rider_offers")
