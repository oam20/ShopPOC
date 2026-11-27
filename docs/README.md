# Architecture Decision Records (ADRs)

This folder records the **significant architectural decisions** for the E-Commerce POC: what was decided, why, and what trade-offs were accepted.

## How to read these (humans and AI coding agents)

- Each ADR is **binding** once its status is `Accepted`. Implement what it says; do not substitute alternatives.
- Every ADR ends with an **"Implementation rules"** section. Treat those as requirements checklists.
- If an ADR conflicts with another document, the **ADR wins** for the decision it covers. Report the conflict instead of silently choosing.
- If you believe a decision is wrong, do **not** work around it. Write a new ADR that supersedes it (see below).

## Index

| ADR | Title | Status | Related docs |
|---|---|---|---|
| [001](001-modular-monolith.md) | Modular monolith over microservices | Accepted | architecture.md |
| [002](002-postgres-fts-first.md) | PostgreSQL full-text search first, dedicated engine later | Accepted | database-design.md §7.1, §8.7 |
| [003](003-reserve-then-commit-inventory.md) | Reserve-then-commit inventory model | Accepted | database-design.md §5.3, §8.1-8.3 |
| [004](004-webhooks-as-payment-truth.md) | Webhooks are the source of truth for payment state | Accepted | architecture.md §7.2, database-design.md §5.6 |
| [005](005-jwt-httponly-cookies-refresh-rotation.md) | JWT in HttpOnly cookies with refresh-token rotation | Accepted | architecture.md §8 |
| [006](006-outbox-pattern.md) | Transactional outbox for reliable async work | Accepted | database-design.md §5.8, §8.5 |

## Status values

| Status | Meaning |
|---|---|
| **Proposed** | Under discussion; not yet binding |
| **Accepted** | Decided and binding |
| **Deprecated** | No longer relevant (feature removed) |
| **Superseded by ADR-XXX** | Replaced by a newer decision (keep the file for history) |

## Rules for maintaining ADRs

1. **One decision per file**, numbered sequentially: `NNN-short-kebab-title.md`.
2. Copy [`000-template.md`](000-template.md) to start a new one.
3. **Never rewrite the decision of an Accepted ADR.** Write a new ADR and mark the old one `Superseded by ADR-XXX`.
4. Typos and clarifications are fine to fix in place.
5. Add every new ADR to the index above.
6. Write the ADR **when the decision is made**, not afterwards.
7. Only record decisions that are costly to reverse or that someone would reasonably question.

## Candidate ADRs (write when the decision is actually made)

- Money stored as integer cents plus currency code
- Idempotency-Key handling for checkout
- Single-origin deployment (proxying `/api/*` through Next.js) vs separate subdomains
- Celery vs ARQ for background jobs
- Hosting target for the public demo (PaaS vs VM)
- Moving search to OpenSearch/Meilisearch (if/when needed)
