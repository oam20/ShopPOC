import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.modules.inventory.models import Inventory, StockReservation


class InventoryRepository:
    """Database access for the Inventory module (owns inventory and stock_reservations)."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_variant_ids(self, variant_ids: list[uuid.UUID]) -> list[Inventory]:
        if not variant_ids:
            return []
        stmt = select(Inventory).where(Inventory.variant_id.in_(variant_ids))
        return list(self.db.scalars(stmt).all())

    def atomic_reserve_variant(self, variant_id: uuid.UUID, quantity: int) -> bool:
        """Atomically reserve stock if on_hand - reserved >= quantity (ADR-003)."""
        stmt = (
            update(Inventory)
            .where(
                Inventory.variant_id == variant_id,
                (Inventory.on_hand - Inventory.reserved) >= quantity,
            )
            .values(reserved=Inventory.reserved + quantity)
            .returning(Inventory.variant_id)
        )
        return self.db.execute(stmt).scalar_one_or_none() is not None

    def create_reservation(
        self,
        *,
        order_id: uuid.UUID,
        variant_id: uuid.UUID,
        quantity: int,
        expires_at: datetime,
    ) -> StockReservation:
        row = StockReservation(
            order_id=order_id,
            variant_id=variant_id,
            quantity=quantity,
            status="active",
            expires_at=expires_at,
        )
        self.db.add(row)
        self.db.flush()
        return row

    def get_reservations_for_order(
        self,
        order_id: uuid.UUID,
        *,
        status: str | None = None,
        for_update: bool = False,
    ) -> list[StockReservation]:
        stmt = (
            select(StockReservation)
            .where(StockReservation.order_id == order_id)
            .order_by(StockReservation.variant_id.asc())
        )
        if status is not None:
            stmt = stmt.where(StockReservation.status == status)
        if for_update:
            stmt = stmt.with_for_update()
        return list(self.db.scalars(stmt).all())

    def commit_variant_stock(self, variant_id: uuid.UUID, quantity: int) -> None:
        stmt = (
            update(Inventory)
            .where(Inventory.variant_id == variant_id)
            .values(
                on_hand=Inventory.on_hand - quantity,
                reserved=Inventory.reserved - quantity,
            )
        )
        self.db.execute(stmt)

    def release_variant_stock(self, variant_id: uuid.UUID, quantity: int) -> None:
        stmt = (
            update(Inventory)
            .where(Inventory.variant_id == variant_id)
            .values(reserved=Inventory.reserved - quantity)
        )
        self.db.execute(stmt)
