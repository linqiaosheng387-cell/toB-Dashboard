"""Routes for reading company master data from gac_user."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ...core.gac_database import get_gac_db
from ...schemas.company import CompanyInfo
from ...services import CompanyService

router = APIRouter(prefix="/companies", tags=["companies"])


@router.get("", response_model=list[CompanyInfo])
def list_companies(gac_db: Session = Depends(get_gac_db)):
    return CompanyService(gac_db).list_companies()
