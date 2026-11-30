"""Platform reliability tables: transactional outbox and idempotency_keys (ADR-006)."""

from collections.abc import Sequence

from alembic import op

revision: str = "010"
down_revision: str | Sequence[str] | None = "009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE outbox (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            aggregate_type text NOT NULL,
            aggregate_id uuid NOT NULL,
            event_type text NOT NULL,
            payload jsonb NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            processed_at timestamptz,
            attempts integer NOT NULL DEFAULT 0,
            last_error text
        );
        """
    )
    op.execute("CREATE INDEX idx_outbox_pending ON outbox (id) WHERE processed_at IS NULL;")
    op.execute("CREATE INDEX idx_outbox_processed ON outbox (processed_at) WHERE processed_at IS NOT NULL;")

    op.execute(
        """
        CREATE TABLE idempotency_keys (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            key text NOT NULL,
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            endpoint text NOT NULL,
            request_hash text NOT NULL,
            response_status integer,
            response_body jsonb,
            locked_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now(),
            expires_at timestamptz NOT NULL,
            CONSTRAINT uq_idempotency_scope UNIQUE (user_id, endpoint, key)
        );
        """
    )
    op.execute("CREATE INDEX idx_idempotency_expires ON idempotency_keys (expires_at);")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS idempotency_keys;")
    op.execute("DROP TABLE IF EXISTS outbox;")
