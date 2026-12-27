"""Append-only field receipts and task votes. Do not infer revisions for old votes."""
from alembic import op
import sqlalchemy as sa
from app.db.r3_migration_v1 import create_table_or_adopt, create_index_or_adopt, install_append_only

revision = "20261213_0050"
down_revision = "20261201_0049"
branch_labels = None
depends_on = None
TABLE = "commercial_skill_events"


def upgrade():
    create_table_or_adopt(
        op, TABLE,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("space_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("memory_id", sa.Uuid(), nullable=False),
        sa.Column("card_revision", sa.Integer(), nullable=False),
        sa.Column("content_digest", sa.String(64), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("task_ref", sa.String(120), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("stream", sa.String(64), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("previous", sa.Uuid(), nullable=True),
        sa.Column("record_id", sa.Uuid(), nullable=True),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("request_digest", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("stream", "position", name="uq_skill_event_position"),
        *(sa.ForeignKeyConstraint([col], [table + ".id"]) for col, table in (
            ("space_id", "decision_knowledge_spaces"), ("project_id", "commercial_opportunities"),
            ("memory_id", "commercial_memory_records"), ("actor_id", "users"),
            ("record_id", "commercial_work_records"),
        )),
    )
    create_index_or_adopt(op, "ix_skill_event_project", TABLE, ["space_id", "project_id", "memory_id"])
    create_index_or_adopt(op, "ix_skill_event_target", TABLE, ["record_id", "position"])
    install_append_only(op, [TABLE])


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT 1 FROM commercial_skill_events LIMIT 1")):
        raise RuntimeError("Cannot discard skill use history")
    op.drop_table(TABLE)
