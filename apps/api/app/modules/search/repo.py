import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session


class SearchRepository:
    """Read-only PostgreSQL FTS + pg_trgm queries for the Search module (ADR-002)."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_category_descendant_ids(self, slug: str) -> list[uuid.UUID] | None:
        """Return category + active descendant IDs for a slug, or None if slug doesn't exist."""
        sql = text(
            """
            WITH RECURSIVE tree AS (
                SELECT id FROM categories WHERE slug = :slug AND is_active
                UNION ALL
                SELECT c.id
                FROM categories c
                JOIN tree t ON c.parent_id = t.id
                WHERE c.is_active
            )
            SELECT id FROM tree;
            """
        )
        rows: list[uuid.UUID] = list(self.db.execute(sql, {"slug": slug}).scalars().all())
        return rows if rows else None

    def search_products(
        self,
        *,
        q: str | None,
        category_ids: list[uuid.UUID] | None,
        min_price: int | None,
        max_price: int | None,
        min_rating: Decimal | None,
        sort: str,
        cursor_sort_val: float | str | None,
        cursor_id: uuid.UUID | None,
        limit: int,
    ) -> list[dict[str, Any]]:
        has_query = bool(q and q.strip())
        clean_q = q.strip() if q else ""

        # Compute sort expression + keyset comparison operator per sort mode
        if sort == "relevance" and has_query:
            sort_expr = "score"
            sort_order_sql = "score DESC, id DESC"
            cursor_cmp_sql = "(score < :cursor_num OR (score = :cursor_num AND id < :cursor_id))"
        elif sort == "price_asc":
            sort_expr = "price_from_cents"
            sort_order_sql = "price_from_cents ASC, id ASC"
            cursor_cmp_sql = (
                "(price_from_cents > :cursor_num OR (price_from_cents = :cursor_num AND id > :cursor_id))"
            )
        elif sort == "price_desc":
            sort_expr = "price_from_cents"
            sort_order_sql = "price_from_cents DESC, id DESC"
            cursor_cmp_sql = (
                "(price_from_cents < :cursor_num OR (price_from_cents = :cursor_num AND id < :cursor_id))"
            )
        elif sort == "rating":
            sort_expr = "avg_rating"
            sort_order_sql = "avg_rating DESC, id DESC"
            cursor_cmp_sql = "(avg_rating < :cursor_num OR (avg_rating = :cursor_num AND id < :cursor_id))"
        else:
            # Default: newest first
            sort_expr = "created_at"
            sort_order_sql = "created_at DESC, id DESC"
            cursor_cmp_sql = "(created_at < :cursor_ts OR (created_at = :cursor_ts AND id < :cursor_id))"

        where_clauses = ["p.is_active"]
        params: dict[str, Any] = {
            "q": clean_q,
            "limit_plus_one": limit + 1,
        }

        if has_query:
            where_clauses.append(
                "(p.search_vector @@ websearch_to_tsquery('english', :q) "
                "OR word_similarity(:q, p.name) > 0.3)"
            )
            score_select = (
                "(ts_rank(p.search_vector, websearch_to_tsquery('english', :q)) * 2.0 "
                "+ word_similarity(:q, p.name))::double precision AS score"
            )
        else:
            score_select = "0.0::double precision AS score"

        if category_ids is not None:
            where_clauses.append("p.category_id = ANY(:category_ids)")
            params["category_ids"] = category_ids

        if min_rating is not None:
            where_clauses.append("p.avg_rating >= :min_rating")
            params["min_rating"] = min_rating

        having_clauses: list[str] = []
        if min_price is not None:
            having_clauses.append("MIN(v.price_cents) >= :min_price")
            params["min_price"] = min_price
        if max_price is not None:
            having_clauses.append("MIN(v.price_cents) <= :max_price")
            params["max_price"] = max_price

        having_sql = f"HAVING {' AND '.join(having_clauses)}" if having_clauses else ""

        outer_cursor_sql = ""
        if cursor_sort_val is not None and cursor_id is not None:
            outer_cursor_sql = f"WHERE {cursor_cmp_sql}"
            params["cursor_id"] = cursor_id
            if sort_expr == "created_at":
                params["cursor_ts"] = datetime.fromisoformat(str(cursor_sort_val))
            else:
                params["cursor_num"] = float(cursor_sort_val)

        sql = text(
            f"""
            WITH base AS (
                SELECT
                    p.id,
                    p.name,
                    p.slug,
                    p.brand,
                    p.avg_rating,
                    p.review_count,
                    p.created_at,
                    c.name AS category_name,
                    c.slug AS category_slug,
                    MIN(v.price_cents) AS price_from_cents,
                    (
                        ARRAY_AGG(v.compare_at_price_cents ORDER BY v.price_cents ASC)
                    )[1] AS compare_at_price_cents,
                    (
                        ARRAY_AGG(TRIM(v.currency) ORDER BY v.price_cents ASC)
                    )[1] AS currency,
                    (
                        SELECT pi.storage_key
                        FROM product_images pi
                        WHERE pi.product_id = p.id
                        ORDER BY pi.is_primary DESC, pi.sort_order ASC
                        LIMIT 1
                    ) AS primary_image_key,
                    ARRAY_AGG(v.id) AS variant_ids,
                    {score_select}
                FROM products p
                JOIN categories c ON c.id = p.category_id AND c.is_active
                JOIN product_variants v ON v.product_id = p.id AND v.is_active
                WHERE {' AND '.join(where_clauses)}
                GROUP BY p.id, c.id
                {having_sql}
            )
            SELECT *, {sort_expr} AS sort_key
            FROM base
            {outer_cursor_sql}
            ORDER BY {sort_order_sql}
            LIMIT :limit_plus_one;
            """
        )

        rows = self.db.execute(sql, params).mappings().all()
        return [dict(r) for r in rows]

    def suggest_products(self, q: str, limit: int = 5) -> list[dict[str, Any]]:
        clean_q = q.strip()
        if not clean_q:
            return []

        sql = text(
            """
            SELECT
                p.name,
                p.slug,
                c.name AS category_name,
                MIN(v.price_cents) AS price_from_cents,
                (ARRAY_AGG(TRIM(v.currency) ORDER BY v.price_cents ASC))[1] AS currency,
                (
                    SELECT pi.storage_key
                    FROM product_images pi
                    WHERE pi.product_id = p.id
                    ORDER BY pi.is_primary DESC, pi.sort_order ASC
                    LIMIT 1
                ) AS primary_image_key,
                (p.name ILIKE :prefix) AS is_prefix,
                word_similarity(:q, p.name) AS sim
            FROM products p
            JOIN categories c ON c.id = p.category_id AND c.is_active
            JOIN product_variants v ON v.product_id = p.id AND v.is_active
            WHERE p.is_active
              AND (p.name ILIKE :contains OR word_similarity(:q, p.name) > 0.3)
            GROUP BY p.id, c.id
            ORDER BY is_prefix DESC, sim DESC, p.review_count DESC
            LIMIT :limit;
            """
        )
        rows = (
            self.db.execute(
                sql,
                {
                    "q": clean_q,
                    "prefix": f"{clean_q}%",
                    "contains": f"%{clean_q}%",
                    "limit": limit,
                },
            )
            .mappings()
            .all()
        )
        return [dict(r) for r in rows]
