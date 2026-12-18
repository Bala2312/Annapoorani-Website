from pathlib import Path
import re
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.security import require_permission
from app.db.session import get_db
from sqlalchemy import func

from app.models.dish import Dish, DishComponent
from app.models.ingredient import Ingredient
from app.models.recipe import RecipeSOP
from app.models.stored_file import StoredFile
from app.services.sop_service import SOPService
from app.services.worker_storage import get_worker_object, put_worker_object, uses_object_storage

router = APIRouter()

ALLOWED_DISH_IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
MAX_DISH_IMAGE_BYTES = 5 * 1024 * 1024


def _validate_sop_rows(db: Session, is_combo: bool, rows: list[dict]) -> None:
    if not rows:
        raise HTTPException(status_code=422, detail="Add at least one ingredient or component to the SOP.")

    seen_ids = set()
    for row in rows:
        try:
            row_id = int(row["ingredient_id"])
            quantity = float(row["quantity"])
        except (KeyError, TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail="Each SOP row needs a valid item ID and quantity.") from exc
        if row_id <= 0 or quantity <= 0:
            raise HTTPException(status_code=422, detail="SOP item IDs and quantities must be positive.")
        if row_id in seen_ids:
            raise HTTPException(status_code=422, detail="SOP item IDs must be unique.")
        seen_ids.add(row_id)
        if is_combo:
            exists = db.query(Dish.id).filter(Dish.id == row_id, Dish.is_active.is_(True)).first()
            label = "component dish"
        else:
            exists = db.query(Ingredient.id).filter(Ingredient.id == row_id).first()
            label = "ingredient"
        if exists is None:
            raise HTTPException(status_code=422, detail=f"Selected {label} does not exist or is inactive.")


class DishCreateRequest(BaseModel):
    code: str
    name: str
    description: str = ""
    menu_label: str = Field(default="", max_length=40)
    is_combo: bool = False
    ingredient_rows: list[dict] = []


class DishUpdateRequest(BaseModel):
    code: str
    name: str
    description: str = ""
    menu_label: str = Field(default="", max_length=40)
    is_combo: bool = False
    ingredient_rows: list[dict] = []


@router.post("/dish/{dish_id}/image")
async def upload_dish_image(
    dish_id: int,
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _: object = Depends(require_permission("sop")),
):
    dish = db.query(Dish).filter(Dish.id == dish_id).first()
    if not dish:
        raise HTTPException(status_code=404, detail="Dish not found")

    content_type = (file.content_type or "").lower()
    extension = ALLOWED_DISH_IMAGE_TYPES.get(content_type)
    if not extension:
        raise HTTPException(status_code=422, detail="Upload a JPG, PNG, or WebP image.")

    contents = await file.read(MAX_DISH_IMAGE_BYTES + 1)
    if not contents:
        raise HTTPException(status_code=422, detail="The image file is empty.")
    if len(contents) > MAX_DISH_IMAGE_BYTES:
        raise HTTPException(status_code=422, detail="The image must be 5 MB or smaller.")
    signatures = {
        "image/jpeg": contents.startswith(b"\xff\xd8\xff"),
        "image/png": contents.startswith(b"\x89PNG\r\n\x1a\n"),
        "image/webp": len(contents) >= 12 and contents[:4] == b"RIFF" and contents[8:12] == b"WEBP",
    }
    if not signatures.get(content_type, False):
        raise HTTPException(status_code=422, detail="The file content does not match a JPG, PNG, or WebP image.")

    filename = f"dish-{dish.id}-{uuid4().hex}{extension}"
    if uses_object_storage():
        old_url = dish.image_url or ""
        await put_worker_object(request, f"dishes/{filename}", contents, content_type, db=db)
        dish.image_url = f"/api/sop/images/{filename}"
        if old_url.startswith("/api/sop/images/dish-"):
            stale = db.get(StoredFile, f"dishes/{old_url.rsplit('/', 1)[-1]}")
            if stale is not None:
                db.delete(stale)
    else:
        upload_dir = Path(__file__).resolve().parents[3] / "frontend" / "assets" / "images" / "dishes"
        upload_dir.mkdir(parents=True, exist_ok=True)
        destination = upload_dir / filename
        destination.write_bytes(contents)
        if dish.image_url.startswith("/assets/images/dishes/dish-"):
            old_path = upload_dir / Path(dish.image_url).name
            if old_path.exists():
                old_path.unlink()
        dish.image_url = f"/assets/images/dishes/{filename}"
    db.commit()
    db.refresh(dish)
    return {"message": "Dish image uploaded", "dish_id": dish.id, "image_url": dish.image_url}


@router.get("/images/{image_name}", include_in_schema=False)
async def get_dish_image(image_name: str, request: Request, db: Session = Depends(get_db)):
    if not re.fullmatch(r"dish-\d+-[a-f0-9]{32}\.(?:jpg|png|webp)", image_name):
        raise HTTPException(status_code=404, detail="Image not found.")
    stored = await get_worker_object(request, f"dishes/{image_name}", db=db)
    if stored is None:
        raise HTTPException(status_code=404, detail="Image not found.")
    contents, content_type = stored
    if content_type not in ALLOWED_DISH_IMAGE_TYPES:
        raise HTTPException(status_code=404, detail="Image not found.")
    # Every upload gets a new random name, so the bytes behind a name never change.
    return Response(
        content=contents,
        media_type=content_type,
        headers={"Cache-Control": "public, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/dishes")
def list_dishes(db: Session = Depends(get_db), _: object = Depends(require_permission("sop"))):
    dishes = SOPService.list_dishes(db)
    return {
        "dishes": [
            {
                "id": dish.id,
                "code": dish.code,
                "name": dish.name,
                "description": dish.description,
                "menu_label": dish.menu_label,
                "image_url": dish.image_url,
                "is_combo": dish.is_combo,
                "has_sop": bool(dish.components if dish.is_combo else dish.recipes),
            }
            for dish in dishes
        ]
    }


@router.get("/dish/{dish_id}")
def get_dish(dish_id: int, db: Session = Depends(get_db), _: object = Depends(require_permission("sop"))):
    dish = db.query(Dish).filter(Dish.id == dish_id).first()
    if not dish:
        raise HTTPException(status_code=404, detail="Dish not found")

    # Get the ingredient rows or component rows based on is_combo
    if dish.is_combo:
        # For combo dish, we get the component dishes (DishComponent)
        components = db.query(DishComponent).filter(DishComponent.parent_dish_id == dish_id).all()
        ingredient_rows = [
            {
                "ingredient_id": comp.component_dish_id,
                "quantity": comp.quantity_per_unit,
                "unit": ""  # Unit is not applicable for component dishes, but we keep the structure for frontend
            }
            for comp in components
        ]
    else:
        # For base dish, we get the ingredients (RecipeSOP)
        latest_version = db.query(func.max(RecipeSOP.version_number)).filter(RecipeSOP.dish_id == dish_id).scalar()
        recipes = db.query(RecipeSOP).filter(
            RecipeSOP.dish_id == dish_id,
            RecipeSOP.version_number == latest_version,
        ).all() if latest_version is not None else []
        ingredient_rows = [
            {
                "ingredient_id": rec.ingredient_id,
                "quantity": rec.quantity_per_base_unit,
                "unit": ""  # Unit is stored in the Ingredient table, but we don't have it here; we'll fetch if needed or leave empty
            }
            for rec in recipes
        ]

    return {
        "id": dish.id,
        "code": dish.code,
        "name": dish.name,
        "description": dish.description,
        "menu_label": dish.menu_label,
        "image_url": dish.image_url,
        "is_combo": dish.is_combo,
        "ingredient_rows": ingredient_rows
    }


@router.post("/dish")
def create_dish(payload: DishCreateRequest, db: Session = Depends(get_db), _: object = Depends(require_permission("sop"))):
    _validate_sop_rows(db, payload.is_combo, payload.ingredient_rows)
    if db.query(Dish).filter((Dish.code == payload.code) | (Dish.name == payload.name)).first():
        raise HTTPException(status_code=400, detail="Dish with that code or name already exists")

    dish = Dish(
        code=payload.code,
        name=payload.name,
        description=payload.description,
        menu_label=payload.menu_label.strip(),
        is_combo=payload.is_combo,
        is_active=True,
    )
    db.add(dish)
    db.flush()  # To get the dish.id

    if dish.is_combo:
        # Store as component dishes (DishComponent)
        for row in payload.ingredient_rows:
            component = DishComponent(
                parent_dish_id=dish.id,
                component_dish_id=row["ingredient_id"],
                quantity_per_unit=row["quantity"]
            )
            db.add(component)
    else:
        # Store as ingredients (RecipeSOP)
        for row in payload.ingredient_rows:
            recipe = RecipeSOP(
                dish_id=dish.id,
                ingredient_id=row["ingredient_id"],
                quantity_per_base_unit=row["quantity"],
                base_unit_count=1  # Assuming 1, as the frontend does not provide base_unit_count
            )
            db.add(recipe)

    try:
        if not SOPService.expand_dish_requirements(db, dish.id):
            raise ValueError("SOP must resolve to at least one inventory ingredient.")
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    db.commit()
    db.refresh(dish)
    return {"message": "Dish created", "dish_id": dish.id, "code": dish.code, "name": dish.name}


@router.put("/dish/{dish_id}")
def update_dish(dish_id: int, payload: DishUpdateRequest, db: Session = Depends(get_db), _: object = Depends(require_permission("sop"))):
    _validate_sop_rows(db, payload.is_combo, payload.ingredient_rows)
    dish = db.query(Dish).filter(Dish.id == dish_id).first()
    if not dish:
        raise HTTPException(status_code=404, detail="Dish not found")
    existing = db.query(Dish).filter(
        (Dish.code == payload.code) | (Dish.name == payload.name),
        Dish.id != dish_id
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail="Dish with that code or name already exists")

    was_combo = dish.is_combo
    dish.code = payload.code
    dish.name = payload.name
    dish.description = payload.description
    dish.menu_label = payload.menu_label.strip()
    dish.is_combo = payload.is_combo

    if dish.is_combo:
        db.query(DishComponent).filter(DishComponent.parent_dish_id == dish_id).delete()
        for row in payload.ingredient_rows:
            component = DishComponent(
                parent_dish_id=dish.id,
                component_dish_id=row["ingredient_id"],
                quantity_per_unit=row["quantity"]
            )
            db.add(component)
    else:
        if was_combo:
            db.query(DishComponent).filter(DishComponent.parent_dish_id == dish_id).delete()
        latest_version = db.query(func.max(RecipeSOP.version_number)).filter(RecipeSOP.dish_id == dish_id).scalar() or 0
        for row in payload.ingredient_rows:
            recipe = RecipeSOP(
                dish_id=dish.id,
                ingredient_id=row["ingredient_id"],
                quantity_per_base_unit=row["quantity"],
                base_unit_count=1,
                version_number=int(latest_version) + 1,
            )
            db.add(recipe)

    try:
        if not SOPService.expand_dish_requirements(db, dish.id):
            raise ValueError("SOP must resolve to at least one inventory ingredient.")
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    db.commit()
    db.refresh(dish)
    return {"message": "Dish updated", "dish_id": dish.id, "code": dish.code, "name": dish.name}