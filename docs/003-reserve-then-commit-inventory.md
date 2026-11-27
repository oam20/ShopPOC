# ADR-003: Reserve-then-commit inventory model

**Status:** Accepted
**Date:** 2026-11-27
**Deciders:** Om
**Related:** database-design.md (sections 5.3, 8.1-8.3, 10), architecture.md (section 5.3 Inventory), ecommerce-system-design.md (section 8.3)

## Context
Payment is asynchronous: the customer pays on Stripe's hosted card element, and confirmation arrives later via webhook. Between "start checkout" and "payment confirmed", stock must not be sold to someone else, yet stock must not stay locked forever if the customer abandons payment. Two customers buying the last item at the same moment must never both succeed (no overselling).

## Options considered
1. **Decrement at checkout start:** simple, but abandoned payments leak stock until manual cleanup.
2. **Decrement only after payment succeeds:** no leak, but allows overselling (two people pay for one item).
3. **Reserve at checkout start, commit on payment success, release on failure/expiry.**

| Criterion | Decrement early | Decrement late | Reserve-then-commit |
|---|---|---|---|
| Prevents overselling | Yes | **No** | Yes |
| Handles abandoned payments | Poor | Good | Good (expiry) |
| Complexity | Low | Low | Medium |
| Auditability | Low | Low | High (reservation rows) |

## Decision
We will use **reserve-then-commit** with a time-limited reservation:
- `inventory` holds `on_hand` and `reserved`; **available = on_hand - reserved**.
- At checkout, reserve stock atomically and create `stock_reservations` rows with `expires_at` (default **15 minutes**, configurable via `RESERVATION_TTL_MIN`).
- On verified payment success, **commit**: decrement `on_hand` and `reserved` together and mark reservations `committed`.
- On cancel, payment failure, or expiry, **release**: decrement `reserved` and mark reservations `released` or `expired`.

## Consequences
**Positive**
- No overselling, even under concurrent checkouts.
- Abandoned checkouts free their stock automatically.
- Reservation rows give an audit trail and make reconciliation easy.

**Negative / trade-offs accepted**
- More moving parts than a naive decrement (reservation table, expiry job).
- Stock can be temporarily unavailable to others while reserved (acceptable, bounded by the TTL).
- Requires a reliable scheduled worker job.

**Risks and mitigations**
- *Expiry job stops running:* alert on lag; reconciliation query compares `inventory.reserved` with the sum of active reservations.
- *Deadlocks when reserving many variants:* always process variants in sorted `variant_id` order.
- *Payment succeeds after reservation expired:* handle explicitly (re-reserve if stock remains, otherwise auto-refund and cancel; see rules).

## Implementation rules
- [ ] Reserve with an **atomic conditional update**:
  `UPDATE inventory SET reserved = reserved + :q WHERE variant_id = :id AND on_hand - reserved >= :q`; zero rows affected means insufficient stock, so roll back the whole checkout.
- [ ] Reservation, order creation, and outbox write happen in **one transaction**; no external calls inside it.
- [ ] Process multiple variants in **ascending `variant_id` order**.
- [ ] Keep the DB constraint `CHECK (on_hand >= 0 AND reserved >= 0 AND reserved <= on_hand)`.
- [ ] One `stock_reservations` row per `(order_id, variant_id)`.
- [ ] Commit/release always run inside a transaction with the order row locked (`SELECT ... FOR UPDATE`) to avoid racing with webhooks and cancellation.
- [ ] A worker job runs **every minute** to expire active reservations (`SKIP LOCKED`, batched), release stock, and move the orders `pending_payment` to `expired` via `OrderService.transition()`.
- [ ] If a success webhook arrives for an order whose reservation expired: try to re-reserve; if that fails, mark the order cancelled and **refund automatically**.
- [ ] Prices and stock are decided server-side; the cart shows availability for UX only and never reserves.
- [ ] Include a concurrency test: N parallel checkouts for the last unit must yield exactly one success.

## Revisit when
- Flash-sale traffic makes single-row contention a bottleneck (move to per-SKU Redis counters or a queued checkout, keeping Postgres as the final arbiter).
- Multi-warehouse inventory is required (reservations must become location-aware).
