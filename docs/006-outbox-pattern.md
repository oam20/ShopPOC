# ADR-006: Transactional outbox for reliable async work

**Status:** Accepted
**Date:** 2026-11-27
**Deciders:** Om
**Related:** architecture.md (sections 5.4, 6, 7.3), database-design.md (sections 5.8, 8.5), ADR-001, ADR-002, ADR-004

## Context
Several actions must trigger side effects: order confirmation emails, search index updates, review aggregate recalculation, notifications. If the API commits business data and then enqueues a job separately, a crash between the two loses the side effect. If it enqueues first and the transaction rolls back, the side effect fires for something that never happened. We have no distributed-transaction coordinator and do not want one.

## Options considered
1. **Enqueue directly after commit:** simple, but can lose events on crash.
2. **Enqueue before commit:** can emit events for rolled-back changes.
3. **Two-phase commit / distributed transaction:** heavy and fragile.
4. **Transactional outbox:** write the event to a table in the same transaction; a worker publishes it afterwards.
5. **CDC (Debezium/WAL streaming):** robust but heavy infrastructure for a POC.

| Criterion | Direct enqueue | 2PC | Outbox | CDC |
|---|---|---|---|---|
| No lost events | **No** | Yes | Yes | Yes |
| No phantom events | **No** | Yes | Yes | Yes |
| Extra infrastructure | None | High | None (a table + worker) | High |
| Delivery semantics | At most once | Exactly once | At least once | At least once |

## Decision
We will use the **transactional outbox pattern**. Domain services insert an `outbox` row in the **same database transaction** as the state change. A **worker dispatcher** polls pending rows using `FOR UPDATE SKIP LOCKED`, publishes them (to the job queue or direct handlers), and marks them processed. Delivery is **at-least-once**, so every consumer must be **idempotent**.

## Consequences
**Positive**
- Events are never lost and never emitted for rolled-back changes.
- Uses only PostgreSQL and the existing worker; no extra infrastructure.
- Provides the seam to extract modules later (Search, Notifications) by consuming events.

**Negative / trade-offs accepted**
- Side effects are eventually consistent (small delay).
- At-least-once delivery forces idempotent handlers.
- The outbox table needs polling, monitoring, and retention cleanup.

**Risks and mitigations**
- *Backlog growth:* alert when pending rows exceed 1000 or the oldest exceeds 5 minutes.
- *Poison events:* cap attempts, record `last_error`, move to a dead-letter state for manual review.
- *Table bloat:* delete processed rows after 14 days.

## Implementation rules
- [ ] Table `outbox(id bigint identity, aggregate_type, aggregate_id, event_type, payload jsonb, created_at, processed_at, attempts, last_error)` as in database-design.md section 5.8.
- [ ] Provide one helper, `emit_event(session, aggregate_type, aggregate_id, event_type, payload)`, in `core.events`; services call it inside their transaction. **Never** enqueue jobs directly from request handlers for domain side effects.
- [ ] Dispatcher query: `SELECT ... FROM outbox WHERE processed_at IS NULL ORDER BY id LIMIT 100 FOR UPDATE SKIP LOCKED`; ensure `idx_outbox_pending` exists.
- [ ] Mark rows processed only after successful handling; on failure increment `attempts`, store `last_error`, and use exponential backoff; after a maximum number of attempts (e.g. 10) flag the event for manual review and alert.
- [ ] Every consumer is **idempotent** (safe to run twice): use natural keys, upserts, or a processed-event check.
- [ ] Event names (past tense, stable): `OrderCreated`, `OrderPaid`, `OrderCancelled`, `OrderShipped`, `OrderRefunded`, `ProductCreated`, `ProductUpdated`, `ProductDeactivated`, `ReviewCreated`, `UserRegistered`, `PasswordResetRequested`.
- [ ] Event payloads are small and versioned (`{"version": 1, ...}`); carry ids plus the minimum data needed, not full entity dumps.
- [ ] Run exactly one dispatcher loop per worker process; multiple workers are safe because of `SKIP LOCKED`.
- [ ] Retention job: delete processed rows older than 14 days.
- [ ] Expose metrics: pending count and age of the oldest pending event.
- [ ] Tests: (a) rolled-back transaction leaves no outbox row, (b) duplicate delivery does not double-send an email.

## Revisit when
- Event volume or latency requirements outgrow polling (consider LISTEN/NOTIFY wake-ups, then CDC or a message broker such as Kafka/SQS).
- Consumers move to separate services that need independent delivery guarantees.
