"""Create space_unit and space_unit_lease.

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-13
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "space_unit",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("unit_no", sa.String(length=32), nullable=False),
        sa.Column("floor_no", sa.Integer(), nullable=False),
        sa.Column("unit_type", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
        sa.Column("capacity_workstations", sa.Integer(), nullable=False),
        sa.Column("area_sqm", sa.Integer(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("unit_type IN ('office','meeting','open_desk','studio')", name="ck_space_unit_unit_type_enum"),
        sa.CheckConstraint("status IN ('active','inactive')", name="ck_space_unit_status_enum"),
        sa.CheckConstraint("capacity_workstations >= 0", name="ck_space_unit_capacity_non_negative"),
        sa.PrimaryKeyConstraint("id", name="pk_space_unit"),
    )
    op.create_index("ix_space_unit_org_id", "space_unit", ["org_id"])
    op.create_index("ix_space_unit_site_id", "space_unit", ["site_id"])
    op.create_index("ix_space_unit_deleted_at", "space_unit", ["deleted_at"])
    op.create_index(
        "uq_space_unit_live_no",
        "space_unit",
        ["org_id", "site_id", "unit_no"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )

    op.create_table(
        "space_unit_lease",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("lease_no", sa.String(length=32), nullable=False),
        sa.Column("tenant_name", sa.String(length=80), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
        sa.Column("seats", sa.Integer(), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('active','ended')", name="ck_space_unit_lease_status_enum"),
        sa.CheckConstraint("seats >= 0", name="ck_space_unit_lease_seats_non_negative"),
        sa.CheckConstraint("ends_on >= starts_on", name="ck_space_unit_lease_period_ordered"),
        sa.PrimaryKeyConstraint("id", name="pk_space_unit_lease"),
    )
    op.create_index("ix_space_unit_lease_org_id", "space_unit_lease", ["org_id"])
    op.create_index("ix_space_unit_lease_site_id", "space_unit_lease", ["site_id"])
    op.create_index("ix_space_unit_lease_unit_id", "space_unit_lease", ["unit_id"])
    op.create_index("ix_space_unit_lease_deleted_at", "space_unit_lease", ["deleted_at"])


def downgrade() -> None:
    op.drop_table("space_unit_lease")
    op.drop_table("space_unit")
