"""Bounded preview cache. Tickets reference a single actor and login session."""
from alembic import op
import sqlalchemy as sa
from app.db.r3_migration_v1 import create_table_or_adopt, create_index_or_adopt

revision = "20261213_0051"
down_revision = "20261213_0050"
branch_labels = None
depends_on = None


def upgrade():
    create_table_or_adopt(op, "commercial_pdf_jobs",
        sa.Column("key", sa.String(64), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("seat", sa.Integer()),
        sa.Column("worker", sa.Integer()),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(64)),
        sa.Column("queued", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started", sa.DateTime(timezone=True)),
        sa.Column("until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("result", sa.LargeBinary()),
        sa.PrimaryKeyConstraint("key"), sa.UniqueConstraint("seat"), sa.UniqueConstraint("worker"))
    create_table_or_adopt(op, "commercial_pdf_tickets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("job_key", sa.String(64), nullable=False),
        *(sa.Column(field, sa.Uuid(), nullable=False)
          for field in ("actor_id", "session_id", "project_id", "pack_id")),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("document", sa.String(20), nullable=False),
        sa.Column("content_digest", sa.String(64), nullable=False),
        sa.Column("final", sa.String(16)),
        sa.Column("reason", sa.String(64)),
        sa.PrimaryKeyConstraint("id"))
    create_index_or_adopt(op, "ix_commercial_pdf_tickets_job_key", "commercial_pdf_tickets", ["job_key"])


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT 1 FROM commercial_pdf_jobs WHERE seat IS NOT NULL LIMIT 1")):
        raise RuntimeError("Drain active PDF jobs before downgrade")
    op.drop_table("commercial_pdf_tickets")
    op.drop_table("commercial_pdf_jobs")
