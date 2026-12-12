import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.security import get_current_user
from app.models.customer_profile import CustomerAddress, CustomerProfile
from app.models.dish import Dish
from app.models.recipe import RecipeSOP
from app.models.user import User


router = APIRouter()


class ProfileUpdate(BaseModel):
    full_name: str = Field(default="", max_length=150)
    age: int | None = Field(default=None, ge=1, le=120)
    sex: str = Field(default="", max_length=30)
    favorite_dishes: list[str] = Field(default_factory=list)
    dietary_preferences: str = Field(default="", max_length=500)
    allergy_notes: str = Field(default="", max_length=1000)
    communication_preferences: str = Field(default="", max_length=500)


class AddressInput(BaseModel):
    id: int | None = None
    label: str = Field(default="Home", max_length=50)
    house_flat: str = Field(..., min_length=1, max_length=150)
    street: str = Field(..., min_length=1, max_length=255)
    area: str = Field(..., min_length=1, max_length=150)
    city: str = Field(..., min_length=1, max_length=100)
    pin_code: str = Field(..., min_length=4, max_length=20)
    landmark: str = Field(default="", max_length=255)
    delivery_instructions: str = Field(default="", max_length=1000)
    is_default: bool = False


def _profile(db: Session, user: User) -> CustomerProfile:
    profile = db.query(CustomerProfile).filter(CustomerProfile.user_id == user.id).first()
    if profile is None:
        profile = CustomerProfile(user_id=user.id)
        db.add(profile)
        db.flush()
    return profile


@router.get("/profile")
def get_profile(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    profile = _profile(db, current_user)
    db.commit()
    addresses = db.query(CustomerAddress).filter(CustomerAddress.user_id == current_user.id).order_by(
        CustomerAddress.is_default.desc(), CustomerAddress.id.asc()
    ).all()
    favorites = json.loads(profile.favorite_dishes) if profile.favorite_dishes else []
    return {
        "profile": {
            "name": current_user.full_name,
            "username": current_user.username,
            "email": current_user.email,
            "phone": current_user.mobile_number,
            "age": profile.age,
            "sex": profile.sex,
            "favorite_dishes": favorites if isinstance(favorites, list) else [],
            "dietary_preferences": profile.dietary_preferences,
            "allergy_notes": profile.allergy_notes,
            "communication_preferences": profile.communication_preferences,
        },
        "addresses": [
            {
                "id": address.id,
                "label": address.label,
                "house_flat": address.house_flat,
                "street": address.street,
                "area": address.area,
                "city": address.city,
                "pin_code": address.pin_code,
                "landmark": address.landmark,
                "delivery_instructions": address.delivery_instructions,
                "is_default": address.is_default,
            }
            for address in addresses
        ],
    }


@router.put("/profile")
def update_profile(
    payload: ProfileUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    profile = _profile(db, current_user)
    if payload.full_name.strip():
        current_user.full_name = payload.full_name.strip()
    profile.age = payload.age
    profile.sex = payload.sex.strip()
    profile.favorite_dishes = json.dumps(sorted(set(payload.favorite_dishes)), ensure_ascii=False)
    profile.dietary_preferences = payload.dietary_preferences.strip()
    profile.allergy_notes = payload.allergy_notes.strip()
    profile.communication_preferences = payload.communication_preferences.strip()
    profile.updated_at = datetime.now(timezone.utc)
    db.commit()
    return get_profile(db=db, current_user=current_user)


@router.put("/addresses")
def save_address(
    payload: AddressInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    profile = _profile(db, current_user)
    if payload.is_default:
        db.query(CustomerAddress).filter(CustomerAddress.user_id == current_user.id).update({"is_default": False})

    address = None
    if payload.id:
        address = db.query(CustomerAddress).filter(
            CustomerAddress.id == payload.id,
            CustomerAddress.user_id == current_user.id,
        ).first()
        if address is None:
            raise HTTPException(status_code=404, detail="Saved address not found.")
    else:
        address = CustomerAddress(user_id=current_user.id, profile_id=profile.id)
        db.add(address)

    address.label = payload.label.strip() or "Home"
    address.house_flat = payload.house_flat.strip()
    address.street = payload.street.strip()
    address.area = payload.area.strip()
    address.city = payload.city.strip()
    address.pin_code = payload.pin_code.strip()
    address.landmark = payload.landmark.strip()
    address.delivery_instructions = payload.delivery_instructions.strip()
    address.is_default = payload.is_default
    db.flush()

    if not db.query(CustomerAddress).filter(
        CustomerAddress.user_id == current_user.id,
        CustomerAddress.is_default.is_(True),
    ).first():
        address.is_default = True

    db.commit()
    return get_profile(db=db, current_user=current_user)


@router.delete("/addresses/{address_id}")
def delete_address(
    address_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    address = db.query(CustomerAddress).filter(
        CustomerAddress.id == address_id,
        CustomerAddress.user_id == current_user.id,
    ).first()
    if address is None:
        raise HTTPException(status_code=404, detail="Saved address not found.")
    was_default = address.is_default
    db.delete(address)
    db.flush()
    if was_default:
        replacement = db.query(CustomerAddress).filter(CustomerAddress.user_id == current_user.id).order_by(CustomerAddress.id.asc()).first()
        if replacement:
            replacement.is_default = True
    db.commit()
    return get_profile(db=db, current_user=current_user)


@router.get("/allergy-warnings")
def allergy_warnings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    profile = db.query(CustomerProfile).filter(CustomerProfile.user_id == current_user.id).first()
    allergy_notes = (profile.allergy_notes if profile else "").lower()
    if not allergy_notes:
        return {"warnings": {}}

    terms = [term.strip() for term in allergy_notes.replace(",", "\n").replace(";", "\n").splitlines() if term.strip()]
    warnings = {}
    dishes = db.query(Dish).filter(Dish.is_active.is_(True)).all()
    for dish in dishes:
        matches = []
        dish_text = f"{dish.name} {dish.description}".lower()
        for term in terms:
            if term in dish_text:
                matches.append(term)
        recipes = db.query(RecipeSOP).filter(RecipeSOP.dish_id == dish.id).all()
        for recipe in recipes:
            ingredient_name = recipe.ingredient.name.lower()
            for term in terms:
                if term in ingredient_name and term not in matches:
                    matches.append(term)
        if matches:
            warnings[str(dish.id)] = sorted(set(matches))
    return {"warnings": warnings}
