# ADR-002: PostgreSQL full-text search first, dedicated engine later

**Status:** Accepted
**Date:** 2026-11-27
**Deciders:** Om
**Related:** database-design.md (sections 6.2, 7.1, 8.7), architecture.md (section 5.3 Search)

## Context
The store needs keyword search with filters (category, price, rating), sorting, pagination, and basic typo tolerance over roughly 100K products at most. The POC must stay cheap and simple to operate. A dedicated search engine adds infrastructure, a sync pipeline, and another failure mode, but offers better relevance tuning, facets, and autocomplete.

## Options considered
1. **PostgreSQL FTS** (`tsvector` + GIN) with `pg_trgm` for fuzzy matching.
2. **OpenSearch / Elasticsearch.**
3. **Meilisearch / Typesense.**
4. **Hosted search (Algolia).**

| Criterion | Postgres FTS | OpenSearch | Meilisearch/Typesense | Algolia |
|---|---|---|---|---|
| Extra infrastructure | None | Heavy | Light | None (SaaS) |
| Consistency with catalog | Immediate (same DB) | Eventual | Eventual | Eventual |
| Relevance/typo/facets | Basic-good | Excellent | Very good | Excellent |
| Cost for POC | Free | High | Low | Usage-based |
| Fits ~100K products | Yes | Overkill | Yes | Yes |

## Decision
We will implement search with **PostgreSQL full-text search** (weighted `tsvector` generated column, GIN index) plus **`pg_trgm`** for suggestions and typo tolerance. The Search module will sit behind a **`SearchService` interface** so the backing engine can later be replaced by OpenSearch or Meilisearch fed from outbox events, without changing API contracts.

## Consequences
**Positive**
- Zero extra infrastructure; search results are immediately consistent with the catalog.
- Fewer moving parts to deploy, monitor, and explain.
- The interface boundary keeps a future migration contained.

**Negative / trade-offs accepted**
- Weaker relevance tuning, faceting, synonyms, and multilingual support than a dedicated engine.
- Heavy search load shares the primary database (mitigate with caching and read replicas).

**Risks and mitigations**
- *Slow queries on large result sets:* keyset pagination, partial/GIN indexes, short Redis cache for popular queries.
- *Lock-in to Postgres-specific SQL:* all of it lives inside the Search module's repository.

## Implementation rules
- [ ] `products.search_vector` is a generated stored column: name weight A, brand B, description C (database-design.md section 7.1).
- [ ] Create `idx_products_search_gin` (GIN on `search_vector`) and `idx_products_name_trgm` (GIN trigram on `name`).
- [ ] Use `websearch_to_tsquery` for user input; never string-concatenate user text into SQL.
- [ ] Use **keyset pagination** on `(rank, id)`; no deep `OFFSET`.
- [ ] Only `is_active` products appear in results.
- [ ] Expose search only through `SearchService` (`search()`, `suggest()`); routers never run search SQL directly.
- [ ] Cache popular queries in Redis for about 60 seconds; the product detail page always reads from the catalog tables.
- [ ] Emit catalog events (`ProductCreated/Updated/Deactivated`) through the outbox now, so a future index consumer needs no catalog changes.

## Revisit when
- Search p95 latency exceeds target under realistic load despite indexing and caching.
- Product requirements need facets with counts, synonyms, multilingual analysis, or advanced relevance tuning.
- Catalog size grows well beyond about 500K products.
