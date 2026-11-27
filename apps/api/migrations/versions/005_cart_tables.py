"""Cart tables: carts and cart_items (guest carts live in Redis)."""

from collections.abc import Sequence

from alembic import op

revision: str = "005"
down_revision: str | Sequence[str] | None = "004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE carts (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_carts_user UNIQUE (user_id)
        );
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_carts_updated
        BEFORE UPDATE ON carts
        FOR EACH ROW EXECUTE FUNCTION set_updated_at();
        """
    )

    op.execute(
        """
        CREATE TABLE cart_items (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            cart_id uuid NOT NULL REFERENCES carts(id) ON DELETE CASCADE,
            variant_id uuid NOT NULL REFERENCES product_variants(id) ON DELETE CASCADE,
            quantity integer NOT NULL,
            added_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT ck_cart_items_qty CHECK (quantity BETWEEN 1 AND 99),
            CONSTRAINT uq_cart_items_cart_variant UNIQUE (cart_id, variant_id)
        );
        """
    )
    op.execute("CREATE INDEX idx_cart_items_variant ON cart_items (variant_id);")
    op.execute(
        """
        CREATE TRIGGER trg_cart_items_updated
        BEFORE UPDATE ON cart_items
        FOR EACH ROW EXECUTE FUNCTION set_updated_at();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_cart_items_updated ON cart_items;")
    op.execute("DROP TABLE IF EXISTS cart_items;")
    op.execute("DROP TRIGGER IF EXISTS trg_carts_updated ON carts;")
    op.execute("DROP TABLE IF EXISTS carts;")
