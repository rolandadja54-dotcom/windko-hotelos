import uuid
from typing import Literal
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.deps import get_db, require
from app.core.guard import allowed, found, owned
from app.core.tenant import tenant
from app.models.operations import Guest, Room, RoomCategory
from app.models.tenancy import Hotel

router = APIRouter(prefix="/api/hotels/{hotel_id}", tags=["rooms and guests"])


class Category(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    nightly_price_kobo: int = Field(ge=0, le=10**12)
    capacity: int = Field(ge=1, le=20)


class NewRoom(BaseModel):
    number: str = Field(min_length=1, max_length=20)
    category_id: uuid.UUID


class Status(BaseModel):
    status: Literal["available", "dirty", "out_of_service"]


class NewGuest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    phone: str = Field(pattern=r"^\+?[0-9]{7,15}$")
    email: str | None = None
    marketing_consent: bool = False


def category_view(c):
    return {"id": c.id, "name": c.name, "nightly_price_kobo": c.nightly_price, "capacity": c.capacity}


def room_view(r):
    return {"id": r.id, "number": r.number, "category_id": r.category_id, "status": r.status}


def guest_view(g):
    return {"id": g.id, "full_name": g.full_name, "phone": g.phone, "email": g.email}


@router.post("/room-categories", status_code=201)
def add_category(data: Category, hotel: Hotel = Depends(allowed("rooms.manage", "room_information")), db: Session = Depends(get_db)):
    with tenant(db, hotel.id):
        item = RoomCategory(**owned(hotel), name=data.name, nightly_price=data.nightly_price_kobo, capacity=data.capacity)
        db.add(item)
    db.commit()
    return category_view(item)


@router.get("/room-categories")
def categories(hotel: Hotel = Depends(require("hotel.view")), db: Session = Depends(get_db)):
    with tenant(db, hotel.id):
        result = [category_view(c) for c in db.scalars(select(RoomCategory).order_by(RoomCategory.name))]
    return result


@router.post("/rooms", status_code=201)
def add_room(data: NewRoom, hotel: Hotel = Depends(allowed("rooms.manage", "room_status")), db: Session = Depends(get_db)):
    with tenant(db, hotel.id):
        found(db.get(RoomCategory, data.category_id), "Room category")
        room = Room(**owned(hotel), number=data.number, category_id=data.category_id)
        db.add(room)
    db.commit()
    return room_view(room)


@router.get("/rooms")
def rooms(hotel: Hotel = Depends(require("hotel.view")), db: Session = Depends(get_db)):
    with tenant(db, hotel.id):
        result = [room_view(r) for r in db.scalars(select(Room).order_by(Room.number))]
    return result


@router.patch("/rooms/{room_id}/status")
def set_status(room_id: uuid.UUID, data: Status, hotel: Hotel = Depends(allowed("rooms.status", "room_status")), db: Session = Depends(get_db)):
    with tenant(db, hotel.id):
        room = found(db.get(Room, room_id, with_for_update=True), "Room")
        room.status = data.status
    db.commit()
    return room_view(room)


@router.post("/guests", status_code=201)
def add_guest(data: NewGuest, hotel: Hotel = Depends(allowed("reservations.manage", "booking_enquiries")), db: Session = Depends(get_db)):
    with tenant(db, hotel.id):
        guest = Guest(**owned(hotel), **data.model_dump())
        db.add(guest)
    db.commit()
    return guest_view(guest)


@router.get("/guests")
def guests(phone: str | None = None, limit: int = 50, offset: int = 0,
           hotel: Hotel = Depends(require("reservations.manage")), db: Session = Depends(get_db)):
    query = select(Guest).order_by(Guest.full_name).limit(max(1, min(limit, 100))).offset(max(0, offset))
    if phone:
        query = query.where(Guest.phone == phone)
    with tenant(db, hotel.id):
        result = [guest_view(g) for g in db.scalars(query)]
    return result
