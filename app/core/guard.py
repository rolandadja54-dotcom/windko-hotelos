from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session
from app.core import plans
from app.core.deps import get_db, require
from app.models.tenancy import Hotel


def allowed(permission: str, feature: str):
    """The user's role AND the hotel's plan must both allow the action."""
    def check(hotel: Hotel = Depends(require(permission)), db: Session = Depends(get_db)) -> Hotel:
        plans.check_feature(db, hotel.organization_id, feature)
        return hotel
    return check


def found(item, name: str):
    if item is None:
        raise HTTPException(404, f"{name} not found")
    return item


def owned(hotel: Hotel):
    return {"organization_id": hotel.organization_id, "hotel_id": hotel.id}
