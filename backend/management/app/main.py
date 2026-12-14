"""FastAPI application factory for the single backend application."""
import asyncio
import contextlib
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from order.services.sync_service import sync_order_records
from recharge.services.sync_service import sync_recharge_records
from data_dashboard.services.sync_service import sync_dashboard_snapshot

from sqlalchemy import text
from employee.core.gac_database import GacSessionLocal

from .api.router import api_router
from .core.config import (
    get_dashboard_settings,
    get_order_settings,
    get_recharge_settings,
    get_settings,
)
from .core.database import SessionLocal
from .services.errors import ServiceError


def _log(message: str) -> None:
    print(f"[backend {datetime.now():%Y-%m-%d %H:%M:%S}] {message}", flush=True)


async def _sync_loop(
    interval_seconds: int,
    sync_callable,
    label: str,
) -> None:
    """Run one sync immediately, then repeatedly on the given interval."""
    while True:
        try:
            summary = await asyncio.to_thread(sync_callable)
            _log(
                f"{label}同步完成：抽取 {summary['fetched']} 条，"
                f"写入本地表 {summary['upserted']} 条"
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # keep the loop alive on a transient failure
            _log(f"{label}同步失败（下次自动重试）：{exc}")
        await asyncio.sleep(interval_seconds)


def _seconds_until_next_run(hour: int, minute: int, timezone_name: str) -> float:
    """Seconds from now to the next fixed wall-clock time in the given zone."""
    timezone = ZoneInfo(timezone_name)
    now = datetime.now(timezone)
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:  # today's slot already passed; wait for tomorrow's
        target += timedelta(days=1)
    return (target - now).total_seconds()


async def _daily_dashboard_loop() -> None:
    """Run once at startup, then once every day at the configured fixed time."""
    while True:
        try:
            counts = await asyncio.to_thread(sync_dashboard_snapshot)
            _log(
                "数据总览每日同步完成："
                f"公司快照 {counts['companies']} 行、月度卡片 {counts['monthly']} 行、"
                f"每日趋势 {counts['trend']} 行、订单构成 {counts['composition']} 行"
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # a failed run retries at the next fixed slot
            _log(f"数据总览同步失败（下次定点自动重试）：{exc}")
        settings = get_dashboard_settings()
        wait_seconds = _seconds_until_next_run(
            settings.dashboard_sync_hour,
            settings.dashboard_sync_minute,
            settings.dashboard_timezone,
        )
        _log(f"数据总览下次同步将在 {wait_seconds/3600:.1f} 小时后（每日 {settings.dashboard_sync_hour:02d}:{settings.dashboard_sync_minute:02d}）")
        await asyncio.sleep(wait_seconds)



# Keep pooled connections warm on every remote database: a fresh physical
# connect costs ~3.3s, but a query on a reused connection is only ~0.2-0.4s.
# Pinging both engines at startup pre-warms them, and the cadence stays well
# below each engine's pool_recycle and the remote wait_timeout.
DB_KEEPALIVE_SECONDS = 300


def _db_ping() -> None:
    """Open (first time) or refresh one pooled connection on each database."""
    mgmt_db = SessionLocal()
    gac_db = GacSessionLocal()
    try:
        mgmt_db.execute(text("SELECT 1"))
        gac_db.execute(text("SELECT 1"))
    finally:
        mgmt_db.close()
        gac_db.close()


async def _db_keepalive_loop() -> None:
    """Pre-open connections at startup, then ping both engines on a fixed cadence."""
    while True:
        try:
            await asyncio.to_thread(_db_ping)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # a failed ping retries on the next tick
            _log(f"数据库保活失败（下次自动重试）：{exc}")
        await asyncio.sleep(DB_KEEPALIVE_SECONDS)


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    recharge_interval = get_recharge_settings().recharge_sync_interval_seconds
    order_interval = get_order_settings().order_sync_interval_seconds
    _log(f"启动充值后台同步任务，间隔 {recharge_interval} 秒")
    _log(f"启动订单后台同步任务，间隔 {order_interval} 秒")
    _log("启动数据总览每日同步任务（启动即跑，之后每日定点）")
    _log(f"启动数据库连接预热与保活任务，间隔 {DB_KEEPALIVE_SECONDS} 秒")
    tasks = [
        asyncio.create_task(
            _sync_loop(recharge_interval, sync_recharge_records, "充值")
        ),
        asyncio.create_task(
            _sync_loop(order_interval, sync_order_records, "订单")
        ),
        asyncio.create_task(_daily_dashboard_loop()),
        asyncio.create_task(_db_keepalive_loop()),
    ]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="toB-Dashboard API",
        description="企业用车数据看板：账号权限、公司主数据、充值明细与订单明细（单应用单端口）",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        # Also allow any local dev/preview port (e.g. Vite auto-incrementing ports).
        allow_origin_regex=r"^http://(localhost|127\.0\.0\.1)(:\d+)?$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(ServiceError)
    async def handle_service_error(request: Request, exc: ServiceError):
        return JSONResponse(
            status_code=exc.status_code, content={"detail": exc.message}
        )

    app.include_router(api_router)
    return app


app = create_app()
