import hashlib
import uuid
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.database import engine
from app.models.access import HotelMembership, Permission, User
from app.models.base import Base
from app.models.session import UserSession
from app.models.tenancy import Hotel

bearer = HTTPBearer()


def get_db():
    with Session(engine, expire_on_commit=False) as db:
        yield db


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def current_user(credentials: HTTPAuthorizationCredentials = Depends(bearer), db: Session = Depends(get_db)) -> User:
    user = db.scalar(select(User).join(UserSession, UserSession.user_id == User.id).where(
        UserSession.token_hash == token_hash(credentials.credentials),
        UserSession.revoked_at.is_(None), UserSession.expires_at > func.now(), User.is_active))
    if not user:
        raise HTTPException(401, "Please log in again")
    return user


def require(permission: str):
    def check(hotel_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)) -> Hotel:
        role_id = db.scalar(select(HotelMembership.role_id).where(
            HotelMembership.user_id == user.id, HotelMembership.hotel_id == hotel_id))
        if not role_id:
            raise HTTPException(404, "Hotel not found")
        links = Base.metadata.tables["role_permissions"]
        allowed = db.scalar(select(Permission.id).join(links, links.c.permission_id == Permission.id)
                            .where(links.c.role_id == role_id, Permission.code == permission))
        if not allowed:
            raise HTTPException(403, "Your role does not allow this")
        return db.get(Hotel, hotel_id)
    return check
