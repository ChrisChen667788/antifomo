"""Redacted connector telemetry. No authorization, query, source or provider text."""

import sqlalchemy as sa

from alembic import op
from app.db.r3_migration_v1 import create_index_or_adopt, create_table_or_adopt

revision = "20261213_0052"
down_revision = "20261213_0051"
branch_labels = None
depends_on = None


def upgrade():
    create_table_or_adopt(
        op,
        "commercial_connector_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("space_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid()),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("binding_hash", sa.String(64), nullable=False),
        sa.Column("operation", sa.String(16), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("metrics", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("request_id", "provider", "binding_hash", "attempt", name="uq_connector_probe"),
    )
    create_index_or_adopt(
        op,
        "ix_connector_event_scope",
        "commercial_connector_events",
        ["space_id", "project_id", "provider", "started_at"],
    )


def downgrade():
    op.drop_table("commercial_connector_events")
