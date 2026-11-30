import uuid

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.logging import get_logger
from app.modules.auth.deps import AuthPrincipal, get_current_principal
from app.modules.orders.service import OrderService
from app.modules.payments.service import PaymentService

logger = get_logger(__name__)

router = APIRouter(tags=["payments-webhooks"])


class MockPaymentRequest(BaseModel):
    order_id: uuid.UUID
    outcome: str = "succeed"  # "succeed" | "fail"


def _dispatch_webhook(db: Session, *, raw_body: bytes, signature_header: str) -> dict[str, object]:
    payment_service = PaymentService(db)
    outcome = payment_service.ingest_stripe_webhook(
        raw_body=raw_body,
        signature_header=signature_header,
    )
    if outcome.duplicate:
        return {"received": True, "duplicate": True}

    assert outcome.webhook_event_id is not None
    order_service = OrderService(db)

    try:
        if outcome.order_id is not None:
            if outcome.event_type == "payment_intent.succeeded":
                res = order_service.mark_paid(
                    order_id=outcome.order_id,
                    paid_amount_cents=outcome.amount_cents,
                    paid_currency=outcome.currency,
                )
                if res.action == "cancelled_needs_refund":
                    payment_service.issue_refund(
                        order_id=outcome.order_id,
                        reason="late_payment_after_expiry_out_of_stock",
                    )
            elif outcome.event_type in {"payment_intent.payment_failed", "payment_intent.canceled"}:
                order_service.mark_payment_failed(
                    order_id=outcome.order_id,
                    reason=outcome.failure_reason or outcome.event_type,
                )
            elif outcome.event_type == "charge.refunded":
                order_service.mark_refunded(order_id=outcome.order_id)

        payment_service.mark_webhook_processed(outcome.webhook_event_id)
    except Exception as exc:
        logger.exception("webhook_processing_failed", event_id=str(outcome.webhook_event_id))
        payment_service.mark_webhook_processed(outcome.webhook_event_id, error=str(exc))

    return {"received": True, "duplicate": False, "event_type": outcome.event_type}


@router.post("/webhooks/stripe")
async def stripe_webhook(
    request: Request,
    stripe_signature: str = Header(default="", alias="Stripe-Signature"),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Receive signed Stripe webhooks (raw body preserved; public, no cookie auth)."""
    raw_body = await request.body()
    return _dispatch_webhook(db, raw_body=raw_body, signature_header=stripe_signature)


@router.post("/payments/mock-complete")
def simulate_mock_payment_webhook(
    payload: MockPaymentRequest,
    principal: AuthPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Local dev simulator: creates a signed webhook event and routes it through the real webhook handler."""
    # Ensure caller owns the order first
    OrderService(db).get_order(
        payload.order_id,
        user_id=principal.id,
        is_admin=(principal.role == "admin"),
    )
    raw_body, sig_header = PaymentService(db).build_mock_webhook_payload(
        order_id=payload.order_id,
        outcome=payload.outcome,
    )
    return _dispatch_webhook(db, raw_body=raw_body, signature_header=sig_header)
