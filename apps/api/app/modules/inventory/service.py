import uuid

from sqlalchemy.orm import Session

from app.modules.inventory.repo import InventoryRepository


class InventoryService:
    """Inventory business interface (read availability in Phase 1; reserve/commit in Phase 3)."""

    def __init__(self, db: Session) -> None:
        self.repo = InventoryRepository(db)

    def get_availability_map(self, variant_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        """Return {variant_id: available_qty} where available = max(on_hand - reserved, 0)."""
        rows = self.repo.get_by_variant_ids(variant_ids)
        availability: dict[uuid.UUID, int] = {vid: 0 for vid in variant_ids}
        for row in rows:
            availability[row.variant_id] = max(row.on_hand - row.reserved, 0)
        return availability
