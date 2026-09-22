from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.core.security import require_permission
from backend.app.db.session import get_db
from backend.app.services.menu_service import MenuService

router = APIRouter()


@router.get("/today")
def menu_for_today(db: Session = Depends(get_db), _: object = Depends(require_permission("menu"))):
    return {"menu": MenuService.get_menu_for_service(db)}


@router.post("/save")
def save_menu(menu_items: list | None = None, db: Session = Depends(get_db), _: object = Depends(require_permission("menu"))):
    data = menu_items or MenuService.get_menu_for_service(db)
    return MenuService.save_menu(db, data)
