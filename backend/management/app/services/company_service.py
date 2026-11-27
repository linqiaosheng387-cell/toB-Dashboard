"""Read company master data from the gac_user database."""
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ..schemas.company import CompanyInfo
from .errors import ServiceError

_LIST_COMPANIES_SQL = text(
    "SELECT company_id, company_name FROM company_info ORDER BY company_id"
)


class CompanyService:
    def __init__(self, gac_db: Session):
        self.gac_db = gac_db

    def list_companies(self) -> list[CompanyInfo]:
        try:
            rows = self.gac_db.execute(_LIST_COMPANIES_SQL).all()
        except SQLAlchemyError as exc:
            raise ServiceError(
                "无法读取公司列表，请检查 gac_user 数据库连接配置", 503
            ) from exc
        return [
            CompanyInfo(company_id=row.company_id, company_name=row.company_name)
            for row in rows
        ]
