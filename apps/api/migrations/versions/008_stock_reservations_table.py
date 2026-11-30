"""Stock reservations table (ADR-003 reserve-then-commit)."""

from collections.abc import Sequence

from alembic import op

revision: str = "008"
down_revision: str | Sequence[str] | None = "007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE stock_reservations (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            order_id uuid NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
            variant_id uuid NOT NULL REFERENCES product_variants(id) ON DELETE RESTRICT,
            quantity integer NOT NULL,
            status reservation_status NOT NULL DEFAULT 'active',
            expires_at timestamptz NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            resolved_at timestamptz,
            CONSTRAINT ck_reservations_qty CHECK (quantity > 0),
            CONSTRAINT uq_stock_reservations_order_variant UNIQUE (order_id, variant_id)
        );
        """
    )
    op.execute(
        "CREATE INDEX idx_reservations_expiry ON stock_reservations (expires_at) WHERE status = 'active';"
    )
    op.execute("CREATE INDEX idx_reservations_order ON stock_reservations (order_id);")
    op.execute(
        "CREATE INDEX idx_reservations_variant ON stock_reservations (variant_id) WHERE status = 'active';"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS stock_reservations;")
