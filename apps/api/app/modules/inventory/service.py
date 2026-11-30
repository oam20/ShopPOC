import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.errors import ConflictError
from app.modules.inventory.repo import InventoryRepository


class InventoryService:
    """Inventory business interface: availability reads, atomic reserve, commit, release (ADR-003)."""

    def __init__(self, db: Session) -> None:
        self.repo = InventoryRepository(db)

    def get_availability_map(self, variant_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        """Return {variant_id: available_qty} where available = max(on_hand - reserved, 0)."""
        rows = self.repo.get_by_variant_ids(variant_ids)
        availability: dict[uuid.UUID, int] = {vid: 0 for vid in variant_ids}
        for row in rows:
            availability[row.variant_id] = max(row.on_hand - row.reserved, 0)
        return availability

    def reserve_items(
        self,
        *,
        order_id: uuid.UUID,
        items: list[tuple[uuid.UUID, int]],
        expires_at: datetime,
    ) -> None:
        """Reserve stock for all items in ascending variant_id order to prevent deadlocks."""
        for variant_id, qty in sorted(items, key=lambda pair: str(pair[0])):
            ok = self.repo.atomic_reserve_variant(variant_id, qty)
            if not ok:
                available = self.get_availability_map([variant_id]).get(variant_id, 0)
                raise ConflictError(
                    code="OUT_OF_STOCK",
                    message="Insufficient stock available for one or more items",
                    details={
                        "variant_id": str(variant_id),
                        "requested": qty,
                        "available": available,
                    },
                )
            self.repo.create_reservation(
                order_id=order_id,
                variant_id=variant_id,
                quantity=qty,
                expires_at=expires_at,
            )

    def commit_order_reservations(self, order_id: uuid.UUID) -> bool:
        """Convert active reservations into real on_hand decrements after payment succeeds."""
        active = self.repo.get_reservations_for_order(order_id, status="active", for_update=True)
        if not active:
            return False

        now = datetime.now(UTC)
        for res in active:
            self.repo.commit_variant_stock(res.variant_id, res.quantity)
            res.status = "committed"
            res.resolved_at = now
        return True

    def release_order_reservations(self, order_id: uuid.UUID, *, new_status: str = "released") -> int:
        """Release active stock holds on order cancellation or expiry."""
        active = self.repo.get_reservations_for_order(order_id, status="active", for_update=True)
        if not active:
            return 0

        now = datetime.now(UTC)
        for res in active:
            self.repo.release_variant_stock(res.variant_id, res.quantity)
            res.status = new_status
            res.resolved_at = now
        return len(active)

    def try_re_reserve_and_commit(
        self,
        *,
        order_id: uuid.UUID,
        items: list[tuple[uuid.UUID, int]],
    ) -> bool:
        """Attempt to re-reserve and commit stock if a late success webhook arrives after expiry."""
        sorted_items = sorted(items, key=lambda pair: str(pair[0]))
        for variant_id, qty in sorted_items:
            if not self.repo.atomic_reserve_variant(variant_id, qty):
                return False

        now = datetime.now(UTC)
        existing_rows = {
            r.variant_id: r
            for r in self.repo.get_reservations_for_order(order_id, for_update=True)
        }
        for variant_id, qty in sorted_items:
            self.repo.commit_variant_stock(variant_id, qty)
            if variant_id in existing_rows:
                existing_rows[variant_id].status = "committed"
                existing_rows[variant_id].resolved_at = now
        return True
