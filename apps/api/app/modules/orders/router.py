import uuid

from fastapi import APIRouter, Depends, Header
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.modules.auth.deps import AuthPrincipal, get_current_principal
from app.modules.orders.schemas import CheckoutRequest, OrderDetail, OrderSummary
from app.modules.orders.service import OrderService
from app.modules.payments.service import PaymentService

router = APIRouter(tags=["orders"])


@router.post("/checkout", status_code=201)
def checkout(
    payload: CheckoutRequest,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    principal: AuthPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> JSONResponse:
    order_service = OrderService(db)
    status_code, result = order_service.checkout(
        user_id=principal.id,
        user_email=principal.email,
        idempotency_key=idempotency_key,
        shipping_address=payload.shipping_address,
    )

    # Create PaymentIntent outside the order creation DB transaction (database-design.md §10)
    if result.payment_intent_id is None:
        intent = PaymentService(db).create_intent_for_order(
            order_id=result.order.id,
            order_number=result.order.order_number,
            amount_cents=result.order.total_cents,
            currency=result.order.currency,
            idempotency_key=f"checkout:{principal.id}:{idempotency_key.strip()}",
        )
        result = result.model_copy(
            update={
                "payment_intent_id": intent.provider_payment_id,
                "client_secret": intent.client_secret,
                "payment_mode": intent.mode,
            }
        )
        order_service.attach_payment_to_idempotency(
            user_id=principal.id,
            idempotency_key=idempotency_key,
            response_obj=result,
        )

    return JSONResponse(status_code=status_code, content=result.model_dump(mode="json"))


@router.get("/orders", response_model=list[OrderSummary])
def list_orders(
    principal: AuthPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[OrderSummary]:
    return OrderService(db).list_orders(principal.id)


@router.get("/orders/{order_id}", response_model=OrderDetail)
def get_order(
    order_id: uuid.UUID,
    principal: AuthPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> OrderDetail:
    return OrderService(db).get_order(
        order_id,
        user_id=principal.id,
        is_admin=(principal.role == "admin"),
    )


@router.post("/orders/{order_id}/cancel", response_model=OrderDetail)
def cancel_order(
    order_id: uuid.UUID,
    principal: AuthPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> OrderDetail:
    return OrderService(db).cancel_order(order_id, user_id=principal.id)
