from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class CreatedPaymentIntent:
    provider_payment_id: str
    client_secret: str
    status: str
    mode: str  # "stripe" | "mock"


@dataclass(frozen=True)
class VerifiedWebhookEvent:
    event_id: str
    event_type: str
    payload: dict[str, Any]


class PaymentProvider(Protocol):
    """Port isolating payment gateway SDKs from domain services (architecture.md §5.3)."""

    def create_payment_intent(
        self,
        *,
        order_id: str,
        order_number: str,
        amount_cents: int,
        currency: str,
        idempotency_key: str,
    ) -> CreatedPaymentIntent: ...

    def verify_webhook(self, *, raw_body: bytes, signature_header: str) -> VerifiedWebhookEvent: ...

    def create_refund(
        self,
        *,
        provider_payment_id: str,
        amount_cents: int,
        reason: str | None,
        idempotency_key: str,
    ) -> str: ...
