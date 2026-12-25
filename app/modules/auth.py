import secrets
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from app.core.deps import bearer, current_user, get_db, token_hash
from app.models.access import User
from app.models.session import UserSession

router = APIRouter(prefix="/api/auth", tags=["auth"])
hasher = PasswordHasher()
failures: dict[str, list[float]] = defaultdict(list)  # in memory; moves to Redis later
EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class Register(BaseModel):
    email: str = Field(pattern=EMAIL, max_length=254)
    password: str = Field(min_length=10, max_length=128)
    full_name: str = Field(min_length=2, max_length=120)


class Login(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)


@router.post("/register", status_code=201)
def register(data: Register, db: Session = Depends(get_db)):
    email = data.email.lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(409, "This email is already registered")
    user = User(email=email, full_name=data.full_name, password_hash=hasher.hash(data.password))
    db.add(user)
    db.commit()
    return {"id": user.id, "email": user.email}


@router.post("/login")
def login(data: Login, db: Session = Depends(get_db)):
    email = data.email.lower()
    failures[email] = [t for t in failures[email] if time.time() - t < 900]
    if len(failures[email]) >= 5:
        raise HTTPException(429, "Too many attempts. Try again in 15 minutes")
    user = db.scalar(select(User).where(User.email == email, User.is_active))
    try:
        if not user:
            raise VerificationError()
        hasher.verify(user.password_hash, data.password)
    except VerificationError:
        failures[email].append(time.time())
        raise HTTPException(401, "Wrong email or password")
    token = secrets.token_urlsafe(32)
    db.add(UserSession(user_id=user.id, token_hash=token_hash(token),
                       expires_at=datetime.now(timezone.utc) + timedelta(days=7)))
    db.commit()
    return {"access_token": token, "token_type": "bearer"}


@router.post("/logout", status_code=204)
def logout(credentials: HTTPAuthorizationCredentials = Depends(bearer),
           user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.execute(update(UserSession).where(UserSession.token_hash == token_hash(credentials.credentials))
               .values(revoked_at=datetime.now(timezone.utc)))
    db.commit()


@router.get("/me")
def me(user: User = Depends(current_user)):
    return {"id": user.id, "email": user.email, "full_name": user.full_name}
