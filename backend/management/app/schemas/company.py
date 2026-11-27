"""Pydantic schemas for company master data read from gac_user.company_info."""
from pydantic import BaseModel


class CompanyInfo(BaseModel):
    company_id: int
    company_name: str
