"""Catalog tables: categories, products, product_variants, product_images."""

from collections.abc import Sequence

from alembic import op

revision: str = "003"
down_revision: str | Sequence[str] | None = "002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE categories (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            parent_id uuid REFERENCES categories(id) ON DELETE RESTRICT,
            name text NOT NULL,
            slug text NOT NULL,
            description text,
            sort_order integer NOT NULL DEFAULT 0,
            is_active boolean NOT NULL DEFAULT true,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_categories_slug UNIQUE (slug),
            CONSTRAINT ck_categories_not_self_parent CHECK (parent_id <> id)
        );
        """
    )
    op.execute("CREATE INDEX idx_categories_parent ON categories (parent_id, sort_order);")
    op.execute(
        """
        CREATE TRIGGER trg_categories_updated
        BEFORE UPDATE ON categories
        FOR EACH ROW EXECUTE FUNCTION set_updated_at();
        """
    )

    op.execute(
        """
        CREATE TABLE products (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            category_id uuid NOT NULL REFERENCES categories(id) ON DELETE RESTRICT,
            name text NOT NULL,
            slug text NOT NULL,
            brand text,
            description text,
            attributes jsonb NOT NULL DEFAULT '{}'::jsonb,
            is_active boolean NOT NULL DEFAULT true,
            avg_rating numeric(3, 2) NOT NULL DEFAULT 0,
            review_count integer NOT NULL DEFAULT 0,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_products_slug UNIQUE (slug),
            CONSTRAINT ck_products_avg_rating CHECK (avg_rating >= 0 AND avg_rating <= 5),
            CONSTRAINT ck_products_review_count CHECK (review_count >= 0)
        );
        """
    )
    op.execute(
        "CREATE INDEX idx_products_category_active "
        "ON products (category_id, created_at DESC) WHERE is_active;"
    )
    op.execute(
        "CREATE INDEX idx_products_attributes_gin ON products USING GIN (attributes jsonb_path_ops);"
    )
    op.execute("CREATE INDEX idx_products_rating ON products (avg_rating DESC) WHERE is_active;")
    op.execute(
        """
        CREATE TRIGGER trg_products_updated
        BEFORE UPDATE ON products
        FOR EACH ROW EXECUTE FUNCTION set_updated_at();
        """
    )

    op.execute(
        """
        CREATE TABLE product_variants (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            product_id uuid NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
            sku text NOT NULL,
            name text,
            options jsonb NOT NULL DEFAULT '{}'::jsonb,
            price_cents integer NOT NULL,
            compare_at_price_cents integer,
            currency char(3) NOT NULL DEFAULT 'INR',
            weight_grams integer,
            is_active boolean NOT NULL DEFAULT true,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_variants_sku UNIQUE (sku),
            CONSTRAINT ck_variants_price CHECK (price_cents >= 0),
            CONSTRAINT ck_variants_compare_at CHECK (
                compare_at_price_cents IS NULL OR compare_at_price_cents >= price_cents
            ),
            CONSTRAINT ck_variants_weight CHECK (weight_grams IS NULL OR weight_grams >= 0)
        );
        """
    )
    op.execute("CREATE INDEX idx_variants_product ON product_variants (product_id) WHERE is_active;")
    op.execute("CREATE INDEX idx_variants_price ON product_variants (price_cents);")
    op.execute(
        """
        CREATE TRIGGER trg_product_variants_updated
        BEFORE UPDATE ON product_variants
        FOR EACH ROW EXECUTE FUNCTION set_updated_at();
        """
    )

    op.execute(
        """
        CREATE TABLE product_images (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            product_id uuid NOT NULL REFERENCES products(id) ON DELETE CASCADE,
            variant_id uuid REFERENCES product_variants(id) ON DELETE SET NULL,
            storage_key text NOT NULL,
            alt_text text,
            sort_order integer NOT NULL DEFAULT 0,
            is_primary boolean NOT NULL DEFAULT false,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        """
    )
    op.execute("CREATE INDEX idx_images_product ON product_images (product_id, sort_order);")
    op.execute("CREATE UNIQUE INDEX uq_images_primary ON product_images (product_id) WHERE is_primary;")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS product_images;")
    op.execute("DROP TRIGGER IF EXISTS trg_product_variants_updated ON product_variants;")
    op.execute("DROP TABLE IF EXISTS product_variants;")
    op.execute("DROP TRIGGER IF EXISTS trg_products_updated ON products;")
    op.execute("DROP TABLE IF EXISTS products;")
    op.execute("DROP TRIGGER IF EXISTS trg_categories_updated ON categories;")
    op.execute("DROP TABLE IF EXISTS categories;")
