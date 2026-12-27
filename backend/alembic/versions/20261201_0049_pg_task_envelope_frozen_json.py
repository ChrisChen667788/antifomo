"""Preserve the immutable task binding when PostgreSQL stores a payload as json."""

from alembic import op

revision = "20261201_0049"
down_revision = "20261118_0048"
branch_labels = None
depends_on = None

# Keep exactly the immutable column set introduced by 0040, including null handling.
FROZEN = (
    "request_id",
    "user_id",
    "mode",
    "capability_key",
    "context_digest",
    "plan_digest",
    "content_digest",
    "effects_digest",
    "model_profile_id",
    "budget_payload",
    "budget_digest",
    "required_scope_payload",
    "scope_digest",
    "deadline",
    "idempotency_key",
    "request_digest",
    "request_payload",
    "rollback_ref",
)
JSON_FIELDS = {"budget_payload", "required_scope_payload", "request_payload"}


def upgrade():
    if op.get_context().dialect.name != "postgresql":
        return

    def frozen_row(row):
        return ", ".join(
            f"{row}.{field}::text" if field in JSON_FIELDS else f"{row}.{field}" for field in FROZEN
        )

    # Native json has no equality operator. Its text preserves the frozen wire representation,
    # including order, whitespace, and duplicate keys. A jsonb cast would normalize these.
    op.execute(f"""
        CREATE OR REPLACE FUNCTION af_reject_task_envelope_frozen_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF ROW({frozen_row("NEW")}) IS DISTINCT FROM ROW({frozen_row("OLD")}) THEN
                RAISE EXCEPTION 'Task envelope frozen fields cannot change';
            END IF;
            RETURN NEW;
        END
        $$
    """)


def downgrade():
    # The corrected function enforces the same 0040 contract and remains usable by older apps.
    # Restoring the previous expression would prevent legitimate state transitions on PostgreSQL.
    pass
