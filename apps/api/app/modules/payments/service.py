import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, NotFoundError
from app.core.logging import get_logger
from app.modules.payments.models import Payment
from app.modules.payments.provider import CreatedPaymentIntent, PaymentProvider
from app.modules.payments.repo import PaymentsRepository
from app.modules.payments.stripe_adapter import build_stripe_signature_header, get_payment_provider

logger = get_logger(__name__)


@dataclass(frozen=True)
class WebhookOutcome:
    duplicate: bool
    webhook_event_id: uuid.UUID | None
    event_type: str
    order_id: uuid.UUID | None
    payment_id: uuid.UUID | None
    provider_payment_id: str | None
    amount_cents: int
    currency: str
    failure_reason: str | None = None


class PaymentService:
    """Payment orchestration, Stripe PaymentIntents, webhook verification, and refunds (ADR-004)."""

    def __init__(self, db: Session, provider: PaymentProvider | None = None) -> None:
        self.db = db
        self.repo = PaymentsRepository(db)
        self.provider = provider or get_payment_provider()

    def create_intent_for_order(
        self,
        *,
        order_id: uuid.UUID,
        order_number: str,
        amount_cents: int,
        currency: str,
        idempotency_key: str,
    ) -> CreatedPaymentIntent:
        existing = self.repo.get_by_idempotency_key(idempotency_key)
        if existing is not None:
            return CreatedPaymentIntent(
                provider_payment_id=existing.provider_payment_id,
                client_secret="",
                status=existing.status,
                mode="stripe" if existing.provider == "stripe" else "mock",
            )

        intent = self.provider.create_payment_intent(
            order_id=str(order_id),
            order_number=order_number,
            amount_cents=amount_cents,
            currency=currency,
            idempotency_key=idempotency_key,
        )

        self.repo.create_payment(
            order_id=order_id,
            provider="stripe",
            provider_payment_id=intent.provider_payment_id,
            status=intent.status,
            amount_cents=amount_cents,
            currency=currency,
            idempotency_key=idempotency_key,
        )
        self.db.commit()
        return intent

    def ingest_stripe_webhook(self, *, raw_body: bytes, signature_header: str) -> WebhookOutcome:
        """Verify raw signature, deduplicate event, and update payment row (ADR-004)."""
        verified = self.provider.verify_webhook(
            raw_body=raw_body,
            signature_header=signature_header,
        )

        event_row = self.repo.insert_webhook_event_if_new(
            provider="stripe",
            provider_event_id=verified.event_id,
            event_type=verified.event_type,
            payload=verified.payload,
        )
        if event_row is None:
            self.db.commit()
            return WebhookOutcome(
                duplicate=True,
                webhook_event_id=None,
                event_type=verified.event_type,
                order_id=None,
                payment_id=None,
                provider_payment_id=None,
                amount_cents=0,
                currency="INR",
            )

        data_obj: dict[str, Any] = verified.payload.get("data", {}).get("object", {})
        provider_payment_id: str | None = None
        if verified.event_type.startswith("payment_intent."):
            provider_payment_id = data_obj.get("id")
        elif verified.event_type == "charge.refunded":
            provider_payment_id = data_obj.get("payment_intent")

        payment: Payment | None = None
        if provider_payment_id:
            payment = self.repo.get_by_provider_payment_id(provider_payment_id, for_update=True)

        order_id: uuid.UUID | None = payment.order_id if payment else None
        if order_id is None:
            raw_order_id = data_obj.get("metadata", {}).get("order_id")
            if raw_order_id:
                order_id = uuid.UUID(str(raw_order_id))

        amount_cents = int(data_obj.get("amount", 0) or 0)
        currency = str(data_obj.get("currency", "inr")).upper()
        failure_reason: str | None = None

        if payment is not None:
            if verified.event_type == "payment_intent.succeeded":
                payment.status = "succeeded"
                payment.paid_at = datetime.now(UTC)
            elif verified.event_type == "payment_intent.payment_failed":
                last_err = data_obj.get("last_payment_error") or {}
                payment.status = "failed"
                payment.failure_code = last_err.get("code")
                payment.failure_message = last_err.get("message")
                failure_reason = payment.failure_message or "payment_failed"
            elif verified.event_type == "payment_intent.canceled":
                payment.status = "cancelled"
                failure_reason = "payment_canceled"
            elif verified.event_type == "charge.refunded":
                payment.status = "refunded"

        self.db.commit()
        return WebhookOutcome(
            duplicate=False,
            webhook_event_id=event_row.id,
            event_type=verified.event_type,
            order_id=order_id,
            payment_id=payment.id if payment else None,
            provider_payment_id=provider_payment_id,
            amount_cents=amount_cents,
            currency=currency,
            failure_reason=failure_reason,
        )

    def mark_webhook_processed(self, webhook_event_id: uuid.UUID, *, error: str | None = None) -> None:
        from app.modules.payments.models import WebhookEvent

        row = self.db.get(WebhookEvent, webhook_event_id)
        if row is not None:
            if error is None:
                row.processed_at = datetime.now(UTC)
                row.error = None
            else:
                row.error = error
            self.db.commit()

    def issue_refund(
        self,
        *,
        order_id: uuid.UUID,
        reason: str,
        requested_by: uuid.UUID | None = None,
    ) -> str:
        payment = self.repo.get_latest_for_order(order_id)
        if payment is None:
            raise NotFoundError("Payment not found for order")

        provider_refund_id = self.provider.create_refund(
            provider_payment_id=payment.provider_payment_id,
            amount_cents=payment.amount_cents,
            reason=reason,
            idempotency_key=f"refund:{payment.id}:{reason}",
        )
        self.repo.create_refund(
            payment_id=payment.id,
            provider_refund_id=provider_refund_id,
            amount_cents=payment.amount_cents,
            reason=reason,
            status="succeeded",
            requested_by=requested_by,
        )
        payment.status = "refunded"
        self.db.commit()
        return provider_refund_id

    def build_mock_webhook_payload(
        self,
        *,
        order_id: uuid.UUID,
        outcome: str,
    ) -> tuple[bytes, str]:
        """Local dev helper: craft and HMAC-sign a Stripe-format webhook event for testing."""
        settings = get_settings()
        if settings.app_env not in {"local", "test"} or settings.stripe_secret_key != "sk_test_replace_me":
            raise AppError(
                code="MOCK_PAYMENTS_DISABLED",
                message="Mock payment simulation is only available in local dev without live Stripe keys",
                status_code=403,
            )

        payment = self.repo.get_latest_for_order(order_id)
        if payment is None:
            raise NotFoundError("No payment intent found for this order")

        event_type = (
            "payment_intent.succeeded" if outcome == "succeed" else "payment_intent.payment_failed"
        )
        event_obj: dict[str, Any] = {
            "id": f"evt_mock_{uuid.uuid4().hex[:20]}",
            "type": event_type,
            "data": {
                "object": {
                    "id": payment.provider_payment_id,
                    "amount": payment.amount_cents,
                    "currency": payment.currency.strip().lower(),
                    "metadata": {"order_id": str(order_id)},
                    **(
                        {
                            "last_payment_error": {
                                "code": "card_declined",
                                "message": "Simulated card decline",
                            }
                        }
                        if outcome != "succeed"
                        else {}
                    ),
                }
            },
        }
        raw_body = json.dumps(event_obj).encode("utf-8")
        sig_header = build_stripe_signature_header(raw_body, settings.stripe_webhook_secret)
        return raw_body, sig_header
