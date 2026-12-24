from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Protocol
from uuid import UUID, uuid4

from app.repositories.items import Item


class ItemStore(Protocol):
    async def save(self, item: Item) -> None: ...

    async def find(self, item_id: UUID) -> Item | None: ...


class ItemNotFound(Exception):
    pass


class ItemService:
    def __init__(self, repository: ItemStore, transaction: Callable[[], AbstractAsyncContextManager[object]]) -> None:
        self._repository = repository
        self._transaction = transaction

    async def create(self, name: str) -> Item:
        item = Item(id=uuid4(), name=name)
        async with self._transaction():
            await self._repository.save(item)
        return item

    async def find(self, item_id: UUID) -> Item:
        item = await self._repository.find(item_id)
        if item is None:
            raise ItemNotFound()
        return item
