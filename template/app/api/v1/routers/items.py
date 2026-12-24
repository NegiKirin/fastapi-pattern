from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status

from app.api.v1.deps import get_item_service
from app.schemas.items import ErrorResponse, ItemCreate, ItemOut, ItemResponse
from app.services.items import ItemService

router = APIRouter(prefix='/items', tags=['items'])
ItemServiceDependency = Annotated[ItemService, Depends(get_item_service)]


@router.post('', response_model=ItemResponse, status_code=status.HTTP_201_CREATED)
async def create_item(payload: ItemCreate, service: ItemServiceDependency) -> ItemResponse:
    item = await service.create(payload.name)
    return ItemResponse(data=ItemOut(id=item.id, name=item.name))


@router.get('/{item_id}', response_model=ItemResponse, responses={404: {'model': ErrorResponse}})
async def get_item(item_id: UUID, service: ItemServiceDependency) -> ItemResponse:
    item = await service.find(item_id)
    return ItemResponse(data=ItemOut(id=item.id, name=item.name))
