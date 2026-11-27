"""Freeze per-source consent, batch receipts and legacy snapshots."""

from alembic import op
import sqlalchemy as sa
from app.db.r3_migration_v1 import create_table_or_adopt

revision = "20261118_0046"
down_revision = "20261030_0045"
branch_labels = None
depends_on = None


def upgrade():
    create_table_or_adopt(
        op,
        "commercial_migration_grants",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("space_id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("source_kind", sa.String(32), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("purpose", sa.String(64), nullable=False),
        sa.Column("source_digest", sa.String(64), nullable=False),
        sa.Column("active_key", sa.String(120)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["space_id"], ["decision_knowledge_spaces.id"]),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"]),
        sa.UniqueConstraint("space_id", "active_key", name="uq_cm_migration_consent"),
    )
    create_table_or_adopt(
        op,
        "commercial_migration_manifests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("space_id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("purpose", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(120), nullable=False),
        sa.Column("request_digest", sa.String(64), nullable=False),
        sa.Column("snapshot_digest", sa.String(64), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["space_id"], ["decision_knowledge_spaces.id"]),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"]),
        sa.UniqueConstraint("space_id", "idempotency_key", name="uq_cm_migration_request"),
    )
    create_table_or_adopt(
        op,
        "commercial_migration_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("manifest_id", sa.Uuid(), nullable=False),
        sa.Column("grant_id", sa.Uuid()),
        sa.Column("active_grant_id", sa.Uuid()),
        sa.Column("source_kind", sa.String(32), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("source_digest", sa.String(64)),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("snapshot", sa.JSON()),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["manifest_id"], ["commercial_migration_manifests.id"]),
        sa.ForeignKeyConstraint(["grant_id"], ["commercial_migration_grants.id"]),
        sa.ForeignKeyConstraint(["active_grant_id"], ["commercial_migration_grants.id"]),
        sa.UniqueConstraint("active_grant_id", name="uq_cm_migration_live_import"),
    )


def downgrade():
    for name in ("commercial_migration_items", "commercial_migration_manifests", "commercial_migration_grants"):
        op.drop_table(name)
