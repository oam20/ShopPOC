"""Extensions, enums, and shared set_updated_at() trigger function."""

from collections.abc import Sequence

from alembic import op

revision: str = "001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. PostgreSQL extensions required across the schema
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto;")
    op.execute("CREATE EXTENSION IF NOT EXISTS citext;")
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm;")

    # 2. Domain enums (database-design.md section 3)
    op.execute("CREATE TYPE user_role AS ENUM ('customer', 'admin');")
    op.execute(
        """
        CREATE TYPE order_status AS ENUM (
            'pending_payment', 'paid', 'processing', 'shipped', 'delivered',
            'cancelled', 'expired', 'refund_requested', 'refunded'
        );
        """
    )
    op.execute(
        """
        CREATE TYPE payment_status AS ENUM (
            'requires_payment_method', 'processing', 'succeeded', 'failed',
            'cancelled', 'refunded', 'partially_refunded'
        );
        """
    )
    op.execute("CREATE TYPE refund_status AS ENUM ('pending', 'succeeded', 'failed');")
    op.execute("CREATE TYPE reservation_status AS ENUM ('active', 'committed', 'released', 'expired');")
    op.execute("CREATE TYPE shipment_status AS ENUM ('preparing', 'shipped', 'delivered', 'returned');")
    op.execute("CREATE TYPE address_type AS ENUM ('shipping', 'billing');")

    # 3. Shared updated_at trigger function (database-design.md section 7.2)
    op.execute(
        """
        CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger AS $$
        BEGIN
            NEW.updated_at = now();
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS set_updated_at();")

    op.execute("DROP TYPE IF EXISTS address_type;")
    op.execute("DROP TYPE IF EXISTS shipment_status;")
    op.execute("DROP TYPE IF EXISTS reservation_status;")
    op.execute("DROP TYPE IF EXISTS refund_status;")
    op.execute("DROP TYPE IF EXISTS payment_status;")
    op.execute("DROP TYPE IF EXISTS order_status;")
    op.execute("DROP TYPE IF EXISTS user_role;")

    op.execute("DROP EXTENSION IF EXISTS pg_trgm;")
    op.execute("DROP EXTENSION IF EXISTS citext;")
    op.execute("DROP EXTENSION IF EXISTS pgcrypto;")
