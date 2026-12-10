from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.planejamento import completo
from app.core.rightsizing import analisar

router = APIRouter()


@router.get("")
def capacidade(dias: int = Query(30, ge=1, le=365), site: str | None = None, db: Session = Depends(get_db)):
    return completo(db, analisar(db, dias, site or None))
