"""Data dashboard module router.

No /api/v1 prefix here: the management aggregate api_router supplies that
prefix and includes this router, so the final paths are
/api/v1/data-dashboard/... on the same port as every other endpoint.
"""
from fastapi import APIRouter

from .routes import data_dashboard

data_dashboard_router = APIRouter()
data_dashboard_router.include_router(data_dashboard.router)
