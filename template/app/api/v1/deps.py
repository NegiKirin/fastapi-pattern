from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_session
from app.repositories.items import ItemRepository
from app.services.items import ItemService


async def get_item_service(session: Annotated[AsyncSession, Depends(get_session)]) -> ItemService:
    return ItemService(ItemRepository(session), session.begin)
