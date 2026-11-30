import hashlib
import hmac
import json
import secrets
import time
import uuid
from typing import Any

import stripe

from app.core.config import get_settings
from app.core.errors import AppError
from app.modules.payments.provider import CreatedPaymentIntent, PaymentProvider, VerifiedWebhookEvent


def build_stripe_signature_header(
    payload_bytes: bytes,
    webhook_secret: str,
    timestamp: int | None = None,
) -> str:
    """Create a Stripe-compatible `t=...,v1=...` HMAC-SHA256 signature header (for local tests/sim)."""
    ts = timestamp or int(time.time())
    signed_payload = f"{ts}.{payload_bytes.decode('utf-8')}".encode()
    sig = hmac.new(webhook_secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    return f"t={ts},v1={sig}"


class StripePaymentProvider(PaymentProvider):
    """Real Stripe API adapter (used whenever a real sk_test_/sk_live_ key is configured)."""

    def __init__(self, secret_key: str, webhook_secret: str) -> None:
        self.client = stripe.StripeClient(secret_key)
        self.webhook_secret = webhook_secret

    def create_payment_intent(
        self,
        *,
        order_id: str,
        order_number: str,
        amount_cents: int,
        currency: str,
        idempotency_key: str,
    ) -> CreatedPaymentIntent:
        try:
            intent = self.client.payment_intents.create(
                params={
                    "amount": amount_cents,
                    "currency": currency.lower(),
                    "automatic_payment_methods": {"enabled": True},
                    "metadata": {"order_id": order_id, "order_number": order_number},
                },
                options={"idempotency_key": idempotency_key},
            )
        except stripe.StripeError as exc:
            raise AppError(
                code="PAYMENT_PROVIDER_ERROR",
                message=f"Could not initialize payment: {exc.user_message or str(exc)}",
                status_code=502,
            ) from exc

        return CreatedPaymentIntent(
            provider_payment_id=intent.id,
            client_secret=intent.client_secret or "",
            status=intent.status,
            mode="stripe",
        )

    def verify_webhook(self, *, raw_body: bytes, signature_header: str) -> VerifiedWebhookEvent:
        try:
            event = stripe.Webhook.construct_event(
                payload=raw_body,
                sig_header=signature_header,
                secret=self.webhook_secret,
            )
        except Exception as exc:
            raise AppError(
                code="INVALID_WEBHOOK_SIGNATURE",
                message="Invalid Stripe webhook signature",
                status_code=400,
            ) from exc

        event_dict: dict[str, Any] = json.loads(raw_body.decode("utf-8"))
        return VerifiedWebhookEvent(
            event_id=str(event["id"]),
            event_type=str(event["type"]),
            payload=event_dict,
        )

    def create_refund(
        self,
        *,
        provider_payment_id: str,
        amount_cents: int,
        reason: str | None,
        idempotency_key: str,
    ) -> str:
        try:
            refund = self.client.refunds.create(
                params={
                    "payment_intent": provider_payment_id,
                    "amount": amount_cents,
                    "metadata": {"reason": reason or "requested"},
                },
                options={"idempotency_key": idempotency_key},
            )
            return str(refund.id)
        except stripe.StripeError as exc:
            raise AppError(
                code="REFUND_FAILED",
                message=f"Payment refund failed: {exc.user_message or str(exc)}",
                status_code=502,
            ) from exc


class LocalMockStripeProvider(PaymentProvider):
    """Local dev/test adapter using real HMAC-SHA256 webhook verification without hitting Stripe network."""

    def __init__(self, webhook_secret: str) -> None:
        self.webhook_secret = webhook_secret

    def create_payment_intent(
        self,
        *,
        order_id: str,
        order_number: str,
        amount_cents: int,
        currency: str,
        idempotency_key: str,
    ) -> CreatedPaymentIntent:
        intent_id = f"pi_mock_{uuid.uuid4().hex[:24]}"
        client_secret = f"{intent_id}_secret_{secrets.token_hex(12)}"
        return CreatedPaymentIntent(
            provider_payment_id=intent_id,
            client_secret=client_secret,
            status="requires_payment_method",
            mode="mock",
        )

    def verify_webhook(self, *, raw_body: bytes, signature_header: str) -> VerifiedWebhookEvent:
        try:
            event = stripe.Webhook.construct_event(
                payload=raw_body,
                sig_header=signature_header,
                secret=self.webhook_secret,
            )
        except Exception as exc:
            raise AppError(
                code="INVALID_WEBHOOK_SIGNATURE",
                message="Invalid webhook signature",
                status_code=400,
            ) from exc

        event_dict: dict[str, Any] = json.loads(raw_body.decode("utf-8"))
        return VerifiedWebhookEvent(
            event_id=str(event["id"]),
            event_type=str(event["type"]),
            payload=event_dict,
        )

    def create_refund(
        self,
        *,
        provider_payment_id: str,
        amount_cents: int,
        reason: str | None,
        idempotency_key: str,
    ) -> str:
        return f"re_mock_{uuid.uuid4().hex[:20]}"


def get_payment_provider() -> PaymentProvider:
    settings = get_settings()
    if settings.stripe_secret_key and settings.stripe_secret_key != "sk_test_replace_me":
        return StripePaymentProvider(
            secret_key=settings.stripe_secret_key,
            webhook_secret=settings.stripe_webhook_secret,
        )
    return LocalMockStripeProvider(webhook_secret=settings.stripe_webhook_secret)
