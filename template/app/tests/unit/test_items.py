import asyncio
from contextlib import nullcontext
from uuid import UUID, uuid4

import pytest

from app.repositories.items import Item
from app.services.items import ItemNotFound, ItemService


class MemoryStore:
    def __init__(self) -> None:
        self.item: Item | None = None

    async def save(self, item: Item) -> None:
        self.item = item

    async def find(self, item_id: UUID) -> Item | None:
        return self.item if self.item and self.item.id == item_id else None


def test_service_creates_and_reads_items() -> None:
    async def check() -> None:
        service = ItemService(MemoryStore(), nullcontext)
        item = await service.create('Notebook')
        assert await service.find(item.id) == item
        with pytest.raises(ItemNotFound):
            await service.find(uuid4())

    asyncio.run(check())
