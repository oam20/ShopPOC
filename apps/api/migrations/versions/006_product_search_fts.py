"""Add PostgreSQL full-text search vector and GIN/trigram indexes on products (ADR-002)."""

from collections.abc import Sequence

from alembic import op

revision: str = "006"
down_revision: str | Sequence[str] | None = "005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE products ADD COLUMN search_vector tsvector
        GENERATED ALWAYS AS (
            setweight(to_tsvector('english', coalesce(name, '')), 'A') ||
            setweight(to_tsvector('english', coalesce(brand, '')), 'B') ||
            setweight(to_tsvector('english', coalesce(description, '')), 'C')
        ) STORED;
        """
    )
    op.execute("CREATE INDEX idx_products_search_gin ON products USING GIN (search_vector);")
    op.execute("CREATE INDEX idx_products_name_trgm ON products USING GIN (name gin_trgm_ops);")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_products_name_trgm;")
    op.execute("DROP INDEX IF EXISTS idx_products_search_gin;")
    op.execute("ALTER TABLE products DROP COLUMN IF EXISTS search_vector;")
