from fastapi import APIRouter

from app.api.v1.routers.items import router as items_router

router = APIRouter(prefix='/api/v1')
router.include_router(items_router)
