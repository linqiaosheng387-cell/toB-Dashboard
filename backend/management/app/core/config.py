"""Application configuration loaded from the shared ``port/.env`` file."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/management/app/core/config.py -> project root is four levels up.
PROJECT_ROOT = Path(__file__).resolve().parents[4]
ENV_FILE = PROJECT_ROOT / "port" / ".env"


class _DbSettings(BaseSettings):
    """Common connection fields and URL builder for one data source."""

    db_host: str
    db_port: int = 3306
    db_user: str
    db_password: str = ""
    db_name: str

    @property
    def database_url(self) -> str:
        return (
            f"mysql+pymysql://{self.db_user}:{self.db_password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}?charset=utf8mb4"
        )


class ManagementSettings(_DbSettings):
    """Management database (accounts / permissions / templates), ``MGMT_`` prefix."""

    model_config = SettingsConfigDict(
        env_file=ENV_FILE, env_prefix="MGMT_", extra="ignore"
    )

    db_host: str = "127.0.0.1"
    db_port: int = 3306
    db_user: str = "root"
    db_password: str = "root"
    db_name: str = "fleet_management"

    cors_origins: str = "http://localhost:8685,http://localhost:4173"
    pbkdf2_iterations: int = 260000

    token_secret: str = "tob-dashboard-please-change-this-secret-key"
    token_expire_seconds: int = 12 * 60 * 60  # 12 hours

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


class GacUserSettings(_DbSettings):
    """Read-only gac_user database (company_info / user_company), ``GAC_USER_`` prefix."""

    model_config = SettingsConfigDict(
        env_file=ENV_FILE, env_prefix="GAC_USER_", extra="ignore"
    )

    db_host: str = "159.138.167.72"
    db_port: str = 63306
    db_user: str = "yunyingread"
    db_password: str = ""
    db_name: str = "gac_user"


class GacPaySettings(_DbSettings):
    """Read-only gac_pay database (pay_sub_account_journal), ``GAC_PAY_`` prefix."""

    model_config = SettingsConfigDict(
        env_file=ENV_FILE, env_prefix="GAC_PAY_", extra="ignore"
    )

    db_host: str = "159.138.167.72"
    db_port: int = 63306
    db_user: str = "yunyingread"
    db_password: str = ""
    db_name: str = "gac_pay"


class RechargeSettings(BaseSettings):
    """Recharge module sync window and cadence (RECHARGE_* keys, no prefix)."""

    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    recharge_cutoff: str = "2026-08-01 00:00:00"
    recharge_sync_interval_seconds: int = 2 * 60 * 60  # 2 hours


class OrderSettings(BaseSettings):
    """Order module sync window and cadence (ORDER_* keys, no prefix)."""

    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    # Only orders created in/after May 2026 are synced; earlier rows are excluded.
    order_cutoff: str = "2026-05-01 00:00:00"
    # The order list scans both sources once an hour.
    order_sync_interval_seconds: int = 60 * 60  # 1 hour


class DashboardSettings(BaseSettings):
    """Data dashboard daily snapshot cadence and Lagride upstream credentials.

    All keys are read from the shared port/.env (no single prefix; the fields
    carry either LAGRIDE_ or DASHBOARD_ names). Credentials stay server-side and
    are never sent to the browser.
    """

    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    # Lagride upstream: gateway handles login/data, web origin is the referer.
    lagride_base_url: str = "https://admin-gateway.lagride.ng"
    lagride_web_origin: str = "https://admin.lagride.ng"
    lagride_account: str = ""
    lagride_password: str = ""
    # Custom gateway headers required on every upstream call.
    lagride_comm_header: str = "1269549793413500928"
    lagride_module: str = "operations-enterpriseCustomers-customerManagement"

    # Fixed-point daily schedule (24-hour clock in the configured timezone).
    dashboard_sync_hour: int = 17
    dashboard_sync_minute: int = 0
    dashboard_timezone: str = "Asia/Shanghai"
    # Inclusive first month materialized for historical lookback.
    dashboard_history_start_month: str = "2026-05"


@lru_cache
def get_settings() -> ManagementSettings:
    return ManagementSettings()


@lru_cache
def get_gac_settings() -> GacUserSettings:
    return GacUserSettings()


@lru_cache
def get_gac_pay_settings() -> GacPaySettings:
    return GacPaySettings()


@lru_cache
def get_recharge_settings() -> RechargeSettings:
    return RechargeSettings()


@lru_cache
def get_order_settings() -> OrderSettings:
    return OrderSettings()


@lru_cache
def get_dashboard_settings() -> DashboardSettings:
    return DashboardSettings()
