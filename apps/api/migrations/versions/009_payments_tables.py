"""Payments, refunds, and webhook_events deduplication tables (ADR-004)."""

from collections.abc import Sequence

from alembic import op

revision: str = "009"
down_revision: str | Sequence[str] | None = "008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE payments (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            order_id uuid NOT NULL REFERENCES orders(id) ON DELETE RESTRICT,
            provider text NOT NULL DEFAULT 'stripe',
            provider_payment_id text NOT NULL,
            status payment_status NOT NULL,
            amount_cents integer NOT NULL,
            currency char(3) NOT NULL DEFAULT 'INR',
            idempotency_key text NOT NULL,
            failure_code text,
            failure_message text,
            paid_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_payments_provider_id UNIQUE (provider_payment_id),
            CONSTRAINT uq_payments_idempotency UNIQUE (idempotency_key),
            CONSTRAINT ck_payments_amount CHECK (amount_cents > 0)
        );
        """
    )
    op.execute("CREATE INDEX idx_payments_order ON payments (order_id, created_at DESC);")
    op.execute(
        "CREATE INDEX idx_payments_stale ON payments (created_at) "
        "WHERE status IN ('requires_payment_method', 'processing');"
    )
    op.execute(
        """
        CREATE TRIGGER trg_payments_updated
        BEFORE UPDATE ON payments
        FOR EACH ROW EXECUTE FUNCTION set_updated_at();
        """
    )

    op.execute(
        """
        CREATE TABLE refunds (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            payment_id uuid NOT NULL REFERENCES payments(id) ON DELETE RESTRICT,
            provider_refund_id text,
            amount_cents integer NOT NULL,
            reason text,
            status refund_status NOT NULL DEFAULT 'pending',
            requested_by uuid REFERENCES users(id) ON DELETE SET NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT ck_refunds_amount CHECK (amount_cents > 0)
        );
        """
    )
    op.execute("CREATE INDEX idx_refunds_payment ON refunds (payment_id);")
    op.execute(
        "CREATE UNIQUE INDEX uq_refunds_provider ON refunds (provider_refund_id) "
        "WHERE provider_refund_id IS NOT NULL;"
    )
    op.execute(
        """
        CREATE TRIGGER trg_refunds_updated
        BEFORE UPDATE ON refunds
        FOR EACH ROW EXECUTE FUNCTION set_updated_at();
        """
    )

    op.execute(
        """
        CREATE TABLE webhook_events (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            provider text NOT NULL,
            provider_event_id text NOT NULL,
            event_type text NOT NULL,
            payload jsonb NOT NULL,
            received_at timestamptz NOT NULL DEFAULT now(),
            processed_at timestamptz,
            error text,
            CONSTRAINT uq_webhook_events_provider_event UNIQUE (provider, provider_event_id)
        );
        """
    )
    op.execute(
        "CREATE INDEX idx_webhook_events_unprocessed ON webhook_events (received_at) "
        "WHERE processed_at IS NULL;"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS webhook_events;")
    op.execute("DROP TRIGGER IF EXISTS trg_refunds_updated ON refunds;")
    op.execute("DROP TABLE IF EXISTS refunds;")
    op.execute("DROP TRIGGER IF EXISTS trg_payments_updated ON payments;")
    op.execute("DROP TABLE IF EXISTS payments;")
