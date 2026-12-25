import uuid
from datetime import datetime
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core import plans
from app.core.deps import current_user, get_db, require
from app.models.access import Plan, PlanLimit, Subscription, User
from app.models.tenancy import Hotel

router = APIRouter(tags=["subscriptions"])


class Change(BaseModel):
    plan: Literal["basic", "standard", "premium"]
    status: Literal["trial", "active", "past_due", "cancelled"] = "active"
    ends_at: AwareDatetime | None = None


@router.get("/api/hotels/{hotel_id}/subscription")
def show(hotel: Hotel = Depends(require("hotel.view")), db: Session = Depends(get_db)):
    subscription = db.scalar(select(Subscription).where(Subscription.organization_id == hotel.organization_id))
    if not subscription:
        raise HTTPException(404, "No subscription")
    limits = db.scalars(select(PlanLimit).where(PlanLimit.plan_id == subscription.plan_id))
    return {"plan": db.get(Plan, subscription.plan_id).code, "status": subscription.status,
            "ends_at": subscription.ends_at,
            "active": plans.active_subscription(db, hotel.organization_id) is not None,
            "features": plans.features(db, hotel.organization_id),
            "limits": {item.code: item.maximum for item in limits}}


@router.put("/api/admin/hotels/{hotel_id}/subscription")
def change(hotel_id: uuid.UUID, data: Change, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not user.is_super_admin:
        raise HTTPException(403, "Super admin only")
    hotel = db.get(Hotel, hotel_id)
    if not hotel:
        raise HTTPException(404, "Hotel not found")
    subscription = db.scalar(select(Subscription).where(Subscription.organization_id == hotel.organization_id))
    if not subscription:
        subscription = Subscription(organization_id=hotel.organization_id)
        db.add(subscription)
    subscription.plan_id = db.scalar(select(Plan.id).where(Plan.code == data.plan))
    subscription.status = data.status
    subscription.ends_at = data.ends_at
    db.commit()
    return {"plan": data.plan, "status": data.status, "ends_at": data.ends_at}
