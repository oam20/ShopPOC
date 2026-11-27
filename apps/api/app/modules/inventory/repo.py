import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.inventory.models import Inventory


class InventoryRepository:
    """Database access for the Inventory module (owns inventory table only)."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_variant_ids(self, variant_ids: list[uuid.UUID]) -> list[Inventory]:
        if not variant_ids:
            return []
        stmt = select(Inventory).where(Inventory.variant_id.in_(variant_ids))
        return list(self.db.scalars(stmt).all())
