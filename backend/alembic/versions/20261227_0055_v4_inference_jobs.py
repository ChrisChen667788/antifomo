"""Local review jobs hold only authorization fingerprints, line numbers and operational metrics."""

import sqlalchemy as sa
from alembic import op
from app.db.r3_migration_v1 import create_index_or_adopt, create_table_or_adopt

revision = "20261227_0055"
down_revision = "20261227_0054"
branch_labels = None
depends_on = None
HOST = "commercial_inference_hosts"
JOB = "commercial_inference_jobs"


def upgrade():
    create_table_or_adopt(
        op,
        HOST,
        sa.Column("id", sa.String(64), nullable=False),
        sa.Column("serial", sa.Integer(), nullable=False),
        sa.Column("state", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    create_table_or_adopt(
        op,
        JOB,
        *(
            sa.Column(name, sa.Uuid(), nullable=False)
            for name in ("id", "actor_id", "project_id")
        ),
        *(
            sa.Column(name, sa.String(64), nullable=False)
            for name in ("request_key", "model_key", "basis")
        ),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deadline", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lease_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("manifest", sa.JSON(), nullable=False),
        sa.Column("metrics", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "actor_id", "project_id", "request_key", name="uq_inference_job_request"
        ),
    )
    create_index_or_adopt(op, "idx_inference_queue", JOB, ["status", "created_at"])


def downgrade():
    if (
        op.get_bind()
        .execute(sa.text("SELECT 1 FROM commercial_inference_jobs LIMIT 1"))
        .first()
    ):
        raise RuntimeError("Keep isolated jobs and roll back the application instead.")
    op.drop_table(JOB)
    op.drop_table(HOST)
