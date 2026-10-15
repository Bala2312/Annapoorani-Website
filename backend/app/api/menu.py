from fastapi import APIRouter, Body, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.security import require_permission
from app.db.session import get_db
from app.services.menu_service import MenuService

router = APIRouter()


@router.get("/today")
def menu_for_today(db: Session = Depends(get_db), _: object = Depends(require_permission("menu"))):
    return {"menu": MenuService.get_menu_for_service(db)}


@router.post("/save")
async def save_menu(request: Request, db: Session = Depends(get_db), _: object = Depends(require_permission("menu"))):
    body = await request.json()
    try:
        return MenuService.save_menu(db, body)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
