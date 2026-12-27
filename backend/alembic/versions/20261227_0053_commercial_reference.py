"""Isolated reference mapping rehearsal, leaving 2.x evidence in place."""

import sqlalchemy as sa
from alembic import op
from app.db.r3_migration_v1 import create_table_or_adopt

revision = "20261227_0053"
down_revision = "20261213_0052"
branch_labels = None
depends_on = None

TABLE = "commercial_reference_mappings"


def upgrade():
    create_table_or_adopt(
        op,
        TABLE,
        sa.Column("id", sa.String(64), nullable=False),
        sa.Column(
            "space_id",
            sa.Uuid(),
            sa.ForeignKey("decision_knowledge_spaces.id"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey("commercial_opportunities.id"),
            nullable=False,
        ),
        *(
            sa.Column(name, sa.String(64), nullable=False)
            for name in (
                "basis",
                "legacy_key",
                "document_digest",
                "text_digest",
                "locator_digest",
                "batch_id",
            )
        ),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "space_id",
            "project_id",
            "basis",
            "legacy_key",
            name="uq_commercial_ref_legacy",
        ),
    )


def downgrade():
    if (
        op.get_bind()
        .execute(sa.text("SELECT 1 FROM commercial_reference_mappings LIMIT 1"))
        .first()
    ):
        raise RuntimeError(
            "Keep reference history. Roll back the application with this additive table retained."
        )
    op.drop_table(TABLE)
