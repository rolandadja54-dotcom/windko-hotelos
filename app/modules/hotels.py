from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.deps import current_user, get_db, require
from app.core.tenant import tenant
from app.core import plans
from app.models.access import HotelMembership, Role, User
from app.models.tenancy import Department, Hotel, Organization

router = APIRouter(prefix="/api/hotels", tags=["hotels"])


class Named(BaseModel):
    name: str = Field(min_length=2, max_length=120)


class Staff(BaseModel):
    email: str
    role: Literal["manager", "receptionist", "housekeeping", "accountant", "maintenance"]


def view(hotel: Hotel):
    return {"id": hotel.id, "name": hotel.name, "currency": hotel.currency, "timezone": hotel.timezone}


def role_id(db: Session, code: str):
    return db.scalar(select(Role.id).where(Role.code == code))


@router.post("", status_code=201)
def create_hotel(data: Named, user: User = Depends(current_user), db: Session = Depends(get_db)):
    owner = role_id(db, "owner")
    organization_id = db.scalar(select(Hotel.organization_id).join(HotelMembership, HotelMembership.hotel_id == Hotel.id)
                                .where(HotelMembership.user_id == user.id, HotelMembership.role_id == owner).limit(1))
    if organization_id:
        plans.check_new_property(db, organization_id)
    else:
        organization = Organization(name=data.name)
        db.add(organization)
        db.flush()
        organization_id = organization.id
        plans.start_trial(db, organization_id)
    hotel = Hotel(organization_id=organization_id, name=data.name)
    db.add(hotel)
    db.flush()
    db.add(HotelMembership(user_id=user.id, hotel_id=hotel.id, role_id=owner))
    db.commit()
    db.refresh(hotel)
    return view(hotel)


@router.get("")
def my_hotels(user: User = Depends(current_user), db: Session = Depends(get_db)):
    query = select(Hotel).join(HotelMembership, HotelMembership.hotel_id == Hotel.id).where(HotelMembership.user_id == user.id)
    return [view(h) for h in db.scalars(query)]


@router.get("/{hotel_id}")
def get_hotel(hotel: Hotel = Depends(require("hotel.view"))):
    return view(hotel)


@router.patch("/{hotel_id}")
def rename_hotel(data: Named, hotel: Hotel = Depends(require("hotel.update")), db: Session = Depends(get_db)):
    hotel.name = data.name
    db.commit()
    return view(hotel)


@router.post("/{hotel_id}/staff", status_code=201)
def add_staff(data: Staff, hotel: Hotel = Depends(require("staff.manage")), db: Session = Depends(get_db)):
    person = db.scalar(select(User).where(User.email == data.email.lower()))
    if not person:
        raise HTTPException(404, "Ask this person to register first")
    plans.check_staff_limit(db, hotel.organization_id, person.id)
    db.add(HotelMembership(user_id=person.id, hotel_id=hotel.id, role_id=role_id(db, data.role)))
    db.commit()
    return {"email": person.email, "role": data.role}


@router.get("/{hotel_id}/departments")
def list_departments(hotel: Hotel = Depends(require("hotel.view")), db: Session = Depends(get_db)):
    with tenant(db, hotel.id):
        return_value = [{"id": d.id, "name": d.name} for d in db.scalars(select(Department).order_by(Department.name))]
    return return_value


@router.post("/{hotel_id}/departments", status_code=201)
def add_department(data: Named, hotel: Hotel = Depends(require("departments.manage")), db: Session = Depends(get_db)):
    with tenant(db, hotel.id):
        department = Department(organization_id=hotel.organization_id, hotel_id=hotel.id, name=data.name)
        db.add(department)
    db.commit()
    return {"id": department.id, "name": department.name}
