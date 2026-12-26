import uuid
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.deps import get_db
from app.core.guard import allowed, found, owned
from app.core.tenant import tenant
from app.core import plans
from app.modules.team import route
from app.models.complaints import Complaint
from app.models.housekeeping import Notification
from app.models.operations import Guest, Room
from app.models.tenancy import Hotel
from app.modules.housekeeping import check_assignee, staff_roles

router = APIRouter(prefix="/api/hotels/{hotel_id}/complaints", tags=["complaints"])
CREATE = allowed("complaints.create", "complaints")
MANAGE = allowed("complaints.manage", "complaints")


class NewComplaint(BaseModel):
    category: Literal["room", "cleanliness", "noise", "staff", "billing", "food", "other"]
    priority: Literal["low", "normal", "high", "urgent"] = "normal"
    description: str = Field(min_length=5, max_length=2000)
    guest_id: uuid.UUID | None = None
    room_id: uuid.UUID | None = None


class Update(BaseModel):
    status: Literal["open", "in_progress", "resolved"] | None = None
    assigned_to: uuid.UUID | None = None
    resolution: str | None = Field(default=None, max_length=2000)


def view(c):
    return {"id": c.id, "category": c.category, "priority": c.priority, "description": c.description,
            "status": c.status, "assigned_to": c.assigned_to, "resolution": c.resolution,
            "guest_id": c.guest_id, "room_id": c.room_id, "created_at": c.created_at}


@router.post("", status_code=201)
def create(data: NewComplaint, hotel: Hotel = Depends(CREATE), db: Session = Depends(get_db)):
    managers = [i for i, (_, role) in staff_roles(db, hotel).items() if role in ("owner", "manager")]
    people = staff_roles(db, hotel)
    automatic = "complaint_automation" in plans.features(db, hotel.organization_id)
    with tenant(db, hotel.id):
        if data.guest_id:
            found(db.get(Guest, data.guest_id), "Guest")
        if data.room_id:
            found(db.get(Room, data.room_id), "Room")
        item = Complaint(**owned(hotel), **data.model_dump())
        db.add(item)
        if automatic:
            route(db, hotel, item, people)
        for user_id in managers:
            db.add(Notification(**owned(hotel), user_id=user_id, message=f"New {data.priority} priority {data.category} complaint"))
        db.flush()
        result = view(item)
    db.commit()
    return result


@router.get("")
def complaints(status: str | None = None, limit: int = 50, offset: int = 0,
               hotel: Hotel = Depends(MANAGE), db: Session = Depends(get_db)):
    query = select(Complaint).order_by(Complaint.created_at.desc()).limit(max(1, min(limit, 100))).offset(max(0, offset))
    if status:
        query = query.where(Complaint.status == status)
    with tenant(db, hotel.id):
        result = [view(c) for c in db.scalars(query)]
    return result


@router.patch("/{complaint_id}")
def update(complaint_id: uuid.UUID, data: Update, hotel: Hotel = Depends(MANAGE), db: Session = Depends(get_db)):
    check_assignee(staff_roles(db, hotel), data.assigned_to)
    with tenant(db, hotel.id):
        item = found(db.get(Complaint, complaint_id, with_for_update=True), "Complaint")
        if data.status == "resolved" and not (data.resolution or item.resolution):
            raise HTTPException(422, "Add a resolution note")
        if data.assigned_to and data.assigned_to != item.assigned_to:
            db.add(Notification(**owned(hotel), user_id=data.assigned_to, message="A complaint was assigned to you"))
        for key, value in data.model_dump(exclude_none=True).items():
            setattr(item, key, value)
        db.flush()
        result = view(item)
    db.commit()
    return result
