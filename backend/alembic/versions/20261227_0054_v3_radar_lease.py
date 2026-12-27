"""One transient shared lease per public quota, independent of project histories."""

import sqlalchemy as sa
from alembic import op
from app.db.r3_migration_v1 import create_table_or_adopt

revision = "20261227_0054"
down_revision = "20261227_0053"
branch_labels = None
depends_on = None
TABLE = "commercial_provider_leases"


def upgrade():
    create_table_or_adopt(
        op,
        TABLE,
        sa.Column("provider", sa.String(40), nullable=False),
        sa.Column("generation", sa.String(36), nullable=False),
        sa.Column("scope_hash", sa.String(64), nullable=False),
        sa.Column("holder_hash", sa.String(64), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("until", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("provider"),
    )


def downgrade():
    if (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT 1 FROM commercial_provider_leases WHERE state != 'idle' AND \"until\" > CURRENT_TIMESTAMP LIMIT 1"
            )
        )
        .first()
    ):
        raise RuntimeError(
            "Wait for active provider leases and retry periods before downgrading."
        )
    op.drop_table(TABLE)
