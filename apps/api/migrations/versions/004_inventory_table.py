"""Inventory table: physical stock and active reservation counts per variant."""

from collections.abc import Sequence

from alembic import op

revision: str = "004"
down_revision: str | Sequence[str] | None = "003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE inventory (
            variant_id uuid PRIMARY KEY REFERENCES product_variants(id) ON DELETE CASCADE,
            on_hand integer NOT NULL DEFAULT 0,
            reserved integer NOT NULL DEFAULT 0,
            low_stock_threshold integer NOT NULL DEFAULT 5,
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT ck_inventory_on_hand CHECK (on_hand >= 0),
            CONSTRAINT ck_inventory_reserved CHECK (reserved >= 0),
            CONSTRAINT ck_inventory_reserved_lte_on_hand CHECK (reserved <= on_hand),
            CONSTRAINT ck_inventory_low_stock_threshold CHECK (low_stock_threshold >= 0)
        );
        """
    )
    op.execute(
        """
        CREATE INDEX idx_inventory_low_stock
        ON inventory (variant_id)
        WHERE on_hand - reserved <= low_stock_threshold;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_inventory_updated
        BEFORE UPDATE ON inventory
        FOR EACH ROW EXECUTE FUNCTION set_updated_at();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_inventory_updated ON inventory;")
    op.execute("DROP TABLE IF EXISTS inventory;")
