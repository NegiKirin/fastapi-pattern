from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, StringConstraints


class ItemCreate(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class ItemOut(BaseModel):
    id: UUID
    name: str


class ItemResponse(BaseModel):
    success: Literal[True] = True
    data: ItemOut


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    success: Literal[False] = False
    error: ErrorDetail
