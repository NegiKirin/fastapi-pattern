from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.items import ItemRow


@dataclass(frozen=True)
class Item:
    id: UUID
    name: str


class ItemRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, item: Item) -> None:
        self._session.add(ItemRow(id=item.id, name=item.name))

    async def find(self, item_id: UUID) -> Item | None:
        row = await self._session.get(ItemRow, item_id)
        return Item(id=row.id, name=row.name) if row is not None else None
