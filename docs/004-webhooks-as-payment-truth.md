# ADR-004: Webhooks are the source of truth for payment state

**Status:** Accepted
**Date:** 2026-11-27
**Deciders:** Om
**Related:** architecture.md (sections 5.3 Payments, 7.2, 7.3), database-design.md (sections 5.6, 8.4), ADR-003, ADR-006

## Context
Payments are completed in the customer's browser through Stripe.js. The browser can close, lose network, or be tampered with before our frontend learns the outcome, and a "success" redirect can be forged or visited directly. Stripe may also deliver events more than once, late, or out of order. Orders must only be marked paid when money has actually been confirmed.

## Options considered
1. **Trust the frontend:** the browser tells the API "payment succeeded".
2. **Trust the redirect/return URL** as proof of payment.
3. **Verified webhooks as the authority**, with a reconciliation job as a safety net.
4. **Synchronous polling only:** the API polls Stripe until the payment resolves.

| Criterion | Frontend trust | Redirect | Webhooks + reconciliation | Polling only |
|---|---|---|---|---|
| Resistant to tampering | **No** | **No** | Yes (signature) | Yes |
| Survives browser closing | No | No | Yes | Partly |
| Handles delayed/failed async methods | No | No | Yes | Yes (costly) |
| Complexity | Low | Low | Medium | Medium |

## Decision
We will treat **verified Stripe webhooks** as the only authority for payment outcomes. The browser is informational only. The API creates a PaymentIntent, returns the `client_secret`, and changes order and payment state **only** when a signature-verified event is processed. A **reconciliation job** polls Stripe for stale pending payments to cover lost or delayed webhooks.

## Consequences
**Positive**
- Payment state cannot be forged from the client.
- Works even if the customer closes the tab right after paying.
- Idempotent event handling makes duplicate deliveries harmless.

**Negative / trade-offs accepted**
- The UI must tolerate a short delay between "paid" and "order confirmed" (poll `GET /orders/{id}`).
- Requires a publicly reachable endpoint and a webhook secret per environment.
- Needs a reconciliation job and a webhook-testing workflow (Stripe CLI).

**Risks and mitigations**
- *Duplicate events:* unique `(provider, provider_event_id)` in `webhook_events`.
- *Out-of-order events:* state transitions are validated by the order state machine; ignore events that would move state backwards.
- *Lost events:* reconciliation job for payments stuck in `requires_payment_method`/`processing`.
- *Forged requests to the endpoint:* mandatory signature verification on the **raw** request body.

## Implementation rules
- [ ] Endpoint: `POST /api/v1/webhooks/stripe`; public, **no cookie auth**, no CSRF requirement, but **signature verification is mandatory** using `STRIPE_WEBHOOK_SECRET`.
- [ ] Verify against the **raw request body** (do not parse or re-serialise JSON before verifying). Reject invalid signatures with HTTP 400.
- [ ] Deduplicate with `INSERT ... ON CONFLICT (provider, provider_event_id) DO NOTHING RETURNING id`; if nothing returns, respond 200 and do nothing.
- [ ] Store the raw payload in `webhook_events`; set `processed_at` on success and `error` on failure so failures can be retried.
- [ ] Respond 2xx quickly. Do heavy work (emails, indexing) via the outbox and worker, not inline.
- [ ] Handle at least: `payment_intent.succeeded`, `payment_intent.payment_failed`, `payment_intent.canceled`, `charge.refunded`.
- [ ] The Payments module **does not write order tables**; it calls `OrderService.mark_paid()` / `mark_payment_failed()`.
- [ ] Verify the event's amount and currency equal the order total before marking paid.
- [ ] Order status changes only through `OrderService.transition()`; invalid transitions are ignored and logged, not raised as errors to Stripe.
- [ ] Create PaymentIntents with an **idempotency key**; store it in `payments.idempotency_key` (unique); put `order_id` in the intent metadata.
- [ ] Frontend never sends totals or marks anything paid; it polls `GET /orders/{id}` after confirming with Stripe.js.
- [ ] Reconciliation job (worker, every few minutes): for payments older than about 10 minutes still pending, fetch the intent from Stripe and apply the same code path as the webhook.
- [ ] Local development uses the Stripe CLI forwarder (`stripe listen --forward-to ...`).

## Revisit when
- Adding a payment provider (introduce a `PaymentProvider` interface per provider with a unified event mapping).
- Supporting asynchronous payment methods with long settlement windows (extend reconciliation and state machine).
