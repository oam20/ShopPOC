import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.modules.payments.models import Payment, Refund, WebhookEvent


class PaymentsRepository:
    """Database access for payments, refunds, and webhook_events."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_idempotency_key(self, idempotency_key: str) -> Payment | None:
        stmt = select(Payment).where(Payment.idempotency_key == idempotency_key)
        return self.db.scalar(stmt)

    def get_by_provider_payment_id(
        self,
        provider_payment_id: str,
        *,
        for_update: bool = False,
    ) -> Payment | None:
        stmt = select(Payment).where(Payment.provider_payment_id == provider_payment_id)
        if for_update:
            stmt = stmt.with_for_update()
        return self.db.scalar(stmt)

    def get_latest_for_order(self, order_id: uuid.UUID) -> Payment | None:
        stmt = (
            select(Payment)
            .where(Payment.order_id == order_id)
            .order_by(Payment.created_at.desc())
            .limit(1)
        )
        return self.db.scalar(stmt)

    def create_payment(
        self,
        *,
        order_id: uuid.UUID,
        provider: str,
        provider_payment_id: str,
        status: str,
        amount_cents: int,
        currency: str,
        idempotency_key: str,
    ) -> Payment:
        row = Payment(
            order_id=order_id,
            provider=provider,
            provider_payment_id=provider_payment_id,
            status=status,
            amount_cents=amount_cents,
            currency=currency,
            idempotency_key=idempotency_key,
        )
        self.db.add(row)
        self.db.flush()
        return row

    def insert_webhook_event_if_new(
        self,
        *,
        provider: str,
        provider_event_id: str,
        event_type: str,
        payload: dict[str, Any],
    ) -> WebhookEvent | None:
        """Deduplicate incoming webhooks using ON CONFLICT DO NOTHING RETURNING id (ADR-004)."""
        stmt = (
            pg_insert(WebhookEvent)
            .values(
                provider=provider,
                provider_event_id=provider_event_id,
                event_type=event_type,
                payload=payload,
            )
            .on_conflict_do_nothing(constraint="uq_webhook_events_provider_event")
            .returning(WebhookEvent.id)
        )
        inserted_id = self.db.execute(stmt).scalar_one_or_none()
        if inserted_id is None:
            return None
        return self.db.get(WebhookEvent, inserted_id)

    def create_refund(
        self,
        *,
        payment_id: uuid.UUID,
        provider_refund_id: str,
        amount_cents: int,
        reason: str | None,
        status: str,
        requested_by: uuid.UUID | None,
    ) -> Refund:
        row = Refund(
            payment_id=payment_id,
            provider_refund_id=provider_refund_id,
            amount_cents=amount_cents,
            reason=reason,
            status=status,
            requested_by=requested_by,
        )
        self.db.add(row)
        self.db.flush()
        return row
