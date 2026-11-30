"""Orders tables: order_number_seq, addresses, orders, order_items, order_status_history, shipments."""

from collections.abc import Sequence

from alembic import op

revision: str = "007"
down_revision: str | Sequence[str] | None = "006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SEQUENCE order_number_seq START 1000;")

    op.execute(
        """
        CREATE TABLE addresses (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            type address_type NOT NULL DEFAULT 'shipping',
            full_name text NOT NULL,
            phone text NOT NULL,
            line1 text NOT NULL,
            line2 text,
            city text NOT NULL,
            state text NOT NULL,
            postal_code text NOT NULL,
            country char(2) NOT NULL DEFAULT 'IN',
            is_default boolean NOT NULL DEFAULT false,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        );
        """
    )
    op.execute("CREATE INDEX idx_addresses_user ON addresses (user_id);")
    op.execute("CREATE UNIQUE INDEX uq_addresses_default ON addresses (user_id, type) WHERE is_default;")
    op.execute(
        """
        CREATE TRIGGER trg_addresses_updated
        BEFORE UPDATE ON addresses
        FOR EACH ROW EXECUTE FUNCTION set_updated_at();
        """
    )

    op.execute(
        """
        CREATE TABLE orders (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            order_number text NOT NULL,
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            status order_status NOT NULL DEFAULT 'pending_payment',
            currency char(3) NOT NULL DEFAULT 'INR',
            subtotal_cents integer NOT NULL,
            discount_cents integer NOT NULL DEFAULT 0,
            shipping_cents integer NOT NULL DEFAULT 0,
            tax_cents integer NOT NULL DEFAULT 0,
            total_cents integer NOT NULL,
            shipping_address jsonb NOT NULL,
            billing_address jsonb,
            customer_email citext NOT NULL,
            placed_at timestamptz,
            cancelled_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_orders_number UNIQUE (order_number),
            CONSTRAINT ck_orders_subtotal CHECK (subtotal_cents >= 0),
            CONSTRAINT ck_orders_discount CHECK (discount_cents >= 0),
            CONSTRAINT ck_orders_shipping CHECK (shipping_cents >= 0),
            CONSTRAINT ck_orders_tax CHECK (tax_cents >= 0),
            CONSTRAINT ck_orders_total CHECK (total_cents >= 0),
            CONSTRAINT ck_orders_total_math CHECK (
                total_cents = subtotal_cents - discount_cents + shipping_cents + tax_cents
            )
        );
        """
    )
    op.execute("CREATE INDEX idx_orders_user_created ON orders (user_id, created_at DESC);")
    op.execute("CREATE INDEX idx_orders_status_created ON orders (status, created_at DESC);")
    op.execute(
        "CREATE INDEX idx_orders_pending ON orders (created_at) WHERE status = 'pending_payment';"
    )
    op.execute("CREATE INDEX idx_orders_placed_at ON orders (placed_at) WHERE placed_at IS NOT NULL;")
    op.execute(
        """
        CREATE TRIGGER trg_orders_updated
        BEFORE UPDATE ON orders
        FOR EACH ROW EXECUTE FUNCTION set_updated_at();
        """
    )

    op.execute(
        """
        CREATE TABLE order_items (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            order_id uuid NOT NULL REFERENCES orders(id) ON DELETE RESTRICT,
            variant_id uuid NOT NULL REFERENCES product_variants(id) ON DELETE RESTRICT,
            product_name text NOT NULL,
            variant_name text,
            sku text NOT NULL,
            unit_price_cents integer NOT NULL,
            quantity integer NOT NULL,
            line_total_cents integer NOT NULL,
            CONSTRAINT ck_order_items_price CHECK (unit_price_cents >= 0),
            CONSTRAINT ck_order_items_qty CHECK (quantity > 0),
            CONSTRAINT ck_order_items_line_total CHECK (line_total_cents = unit_price_cents * quantity)
        );
        """
    )
    op.execute("CREATE INDEX idx_order_items_order ON order_items (order_id);")
    op.execute("CREATE INDEX idx_order_items_variant ON order_items (variant_id);")

    op.execute(
        """
        CREATE TABLE order_status_history (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            order_id uuid NOT NULL REFERENCES orders(id) ON DELETE RESTRICT,
            from_status order_status,
            to_status order_status NOT NULL,
            changed_by uuid REFERENCES users(id) ON DELETE SET NULL,
            reason text,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        """
    )
    op.execute("CREATE INDEX idx_order_history_order ON order_status_history (order_id, created_at);")
    op.execute(
        """
        CREATE OR REPLACE FUNCTION forbid_history_mutation() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'order_status_history is append-only';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_order_status_history_immutable
        BEFORE UPDATE OR DELETE ON order_status_history
        FOR EACH ROW EXECUTE FUNCTION forbid_history_mutation();
        """
    )

    op.execute(
        """
        CREATE TABLE shipments (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            order_id uuid NOT NULL REFERENCES orders(id) ON DELETE RESTRICT,
            carrier text,
            tracking_number text,
            status shipment_status NOT NULL DEFAULT 'preparing',
            shipped_at timestamptz,
            delivered_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        );
        """
    )
    op.execute("CREATE INDEX idx_shipments_order ON shipments (order_id);")
    op.execute(
        "CREATE INDEX idx_shipments_tracking ON shipments (tracking_number) "
        "WHERE tracking_number IS NOT NULL;"
    )
    op.execute(
        """
        CREATE TRIGGER trg_shipments_updated
        BEFORE UPDATE ON shipments
        FOR EACH ROW EXECUTE FUNCTION set_updated_at();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_shipments_updated ON shipments;")
    op.execute("DROP TABLE IF EXISTS shipments;")
    op.execute("DROP TRIGGER IF EXISTS trg_order_status_history_immutable ON order_status_history;")
    op.execute("DROP FUNCTION IF EXISTS forbid_history_mutation();")
    op.execute("DROP TABLE IF EXISTS order_status_history;")
    op.execute("DROP TABLE IF EXISTS order_items;")
    op.execute("DROP TRIGGER IF EXISTS trg_orders_updated ON orders;")
    op.execute("DROP TABLE IF EXISTS orders;")
    op.execute("DROP TRIGGER IF EXISTS trg_addresses_updated ON addresses;")
    op.execute("DROP TABLE IF EXISTS addresses;")
    op.execute("DROP SEQUENCE IF EXISTS order_number_seq;")
