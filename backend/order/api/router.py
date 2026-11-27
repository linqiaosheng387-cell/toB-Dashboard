"""Order module router.

No /api/v1 prefix here: the management aggregate api_router supplies that
prefix and includes this router, so the final paths are /api/v1/order/... on
the same port as every other endpoint.
"""
from fastapi import APIRouter

from .routes import order

order_router = APIRouter()
order_router.include_router(order.router)
