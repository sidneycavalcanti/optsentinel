from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.rightsizing import analisar

router = APIRouter()


@router.get("")
def capacidade(dias: int = Query(30, ge=1, le=90), db: Session = Depends(get_db)):
    return analisar(db, dias)
