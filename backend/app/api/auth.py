from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.app.core.permissions import Role
from backend.app.core.security import create_access_token, hash_password, verify_password
from backend.app.db.session import get_db
from backend.app.models.role import Role as RoleModel
from backend.app.models.user import User

router = APIRouter()


class LoginRequest(BaseModel):
    username: str
    password: str


class RegisterRequest(BaseModel):
    username: str
    email: str
    password: str
    full_name: str


@router.get("/health")
def auth_health():
    return {"status": "auth module ready"}


def ensure_default_admin(db: Session) -> None:
    role = db.query(RoleModel).filter(RoleModel.name == Role.ADMIN.value).first()
    if not role:
        role = RoleModel(name=Role.ADMIN.value, description="Platform administrator")
        db.add(role)
        db.flush()

    user = db.query(User).filter(User.username == "admin").first()
    if not user:
        db.add(
            User(
                username="admin",
                email="admin@cloudkitchen.local",
                password_hash=hash_password("admin123"),
                full_name="Kitchen Admin",
                role_id=role.id,
                is_active=True,
            )
        )
        db.commit()


@router.post("/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    ensure_default_admin(db)
    user = db.query(User).filter(User.username == payload.username).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid username or password")

    return {
        "access_token": create_access_token(user.username),
        "token_type": "bearer",
        "user": {
            "username": user.username,
            "role": user.role.name if user.role else "staff",
            "name": user.full_name,
        },
    }


@router.post("/register")
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    if db.query(User).filter((User.username == payload.username) | (User.email == payload.email)).first():
        raise HTTPException(status_code=400, detail="Username or email already exists")

    role = db.query(RoleModel).filter(RoleModel.name == Role.STAFF.value).first()
    if not role:
        role = RoleModel(name=Role.STAFF.value, description="General staff role")
        db.add(role)
        db.flush()

    user = User(
        username=payload.username,
        email=payload.email,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name,
        role_id=role.id,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return {
        "message": "User registered",
        "user": {
            "username": user.username,
            "email": user.email,
            "role": user.role.name if user.role else role.name,
        },
    }
