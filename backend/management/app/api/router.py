"""Aggregate API router for the single application."""
from fastapi import APIRouter

from data_dashboard.api.router import data_dashboard_router
from employee.api.router import employee_router
from order.api.router import order_router
from recharge.api.router import recharge_router

from .routes import accounts, auth, catalog, companies, templates

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(catalog.router)
api_router.include_router(companies.router)
api_router.include_router(accounts.router)
api_router.include_router(templates.router)
# 充值模块：同样挂在统一的 /api/v1 前缀下（最终路径 /api/v1/recharge/...）
api_router.include_router(recharge_router)
# 员工详情模块：最终路径 /api/v1/employees/...
api_router.include_router(employee_router)
# 订单明细模块：最终路径 /api/v1/order/...
api_router.include_router(order_router)
# 数据总览模块：最终路径 /api/v1/data-dashboard/...
api_router.include_router(data_dashboard_router)
