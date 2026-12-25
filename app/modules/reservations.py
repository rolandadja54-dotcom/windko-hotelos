import secrets
import uuid
from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.core import plans
from app.core.deps import current_user, get_db, require
from app.core.guard import allowed, found, owned
from app.core.tenant import tenant
from app.modules.housekeeping import after_checkout
from app.models.access import User
from app.models.operations import AuditLog, Guest, Payment, Reservation, Room, RoomCategory
from app.models.tenancy import Hotel

router = APIRouter(prefix="/api/hotels/{hotel_id}", tags=["reservations and payments"])
HOLDS = ["pending", "confirmed", "checked_in"]
BOOK = allowed("reservations.manage", "booking_enquiries")
VERIFY = allowed("payments.verify", "manual_payment_verification")


class Stay(BaseModel):
    room_id: uuid.UUID
    check_in: date
    check_out: date


class NewReservation(Stay):
    guest_id: uuid.UUID


class NewPayment(BaseModel):
    amount_kobo: int = Field(gt=0, le=10**12)
    method: Literal["cash", "bank_transfer", "pos"]
    reference: str = Field(min_length=3, max_length=60)


def today(hotel):
    return datetime.now(ZoneInfo(hotel.timezone)).date()


def view(r):
    return {"id": r.id, "reference": r.reference, "guest_id": r.guest_id, "room_id": r.room_id,
            "check_in": r.check_in, "check_out": r.check_out, "status": r.status, "total_kobo": r.total_amount}


def payment_view(p):
    return {"id": p.id, "reservation_id": p.reservation_id, "amount_kobo": p.amount, "method": p.method, "status": p.status}


def paid(db, reservation_id):
    return db.scalar(select(func.coalesce(func.sum(Payment.amount), 0)).where(
        Payment.reservation_id == reservation_id, Payment.status == "verified"))


def get_reservation(db, reservation_id, *statuses):
    item = found(db.get(Reservation, reservation_id, with_for_update=True), "Reservation")
    if statuses and item.status not in statuses:
        raise HTTPException(409, f"Not possible while the reservation is {item.status}")
    return item


def price(db, hotel, stay: Stay):
    if stay.check_out <= stay.check_in or (stay.check_out - stay.check_in).days > 365:
        raise HTTPException(422, "Check-out must be 1 to 365 nights after check-in")
    room = found(db.get(Room, stay.room_id), "Room")
    if room.status == "out_of_service":
        raise HTTPException(409, "This room is out of service")
    return db.get(RoomCategory, room.category_id).nightly_price * (stay.check_out - stay.check_in).days


def log(db, hotel, user, action, item_id):
    db.add(AuditLog(organization_id=hotel.organization_id, user_id=user.id, action=action,
                    details={"hotel_id": str(hotel.id), "id": str(item_id)}))


@router.get("/availability")
def availability(check_in: date, check_out: date, hotel: Hotel = Depends(require("hotel.view")), db: Session = Depends(get_db)):
    if check_out <= check_in:
        raise HTTPException(422, "Check-out must be after check-in")
    busy = select(Reservation.room_id).where(Reservation.status.in_(HOLDS),
                                             Reservation.check_in < check_out, Reservation.check_out > check_in)
    query = select(Room, RoomCategory).join(RoomCategory, RoomCategory.id == Room.category_id).where(
        Room.id.not_in(busy), Room.status != "out_of_service").order_by(Room.number)
    with tenant(db, hotel.id):
        result = [{"room_id": r.id, "number": r.number, "category": c.name, "nightly_price_kobo": c.nightly_price}
                  for r, c in db.execute(query)]
    return result


@router.post("/reservations", status_code=201)
def reserve(data: NewReservation, hotel: Hotel = Depends(BOOK), db: Session = Depends(get_db)):
    if data.check_in < today(hotel):
        raise HTTPException(422, "Check-in cannot be in the past")
    plans.active_subscription(db, hotel.organization_id, lock=True)
    month = today(hotel).replace(day=1)
    used = db.scalar(select(func.count()).select_from(Reservation).where(
        Reservation.organization_id == hotel.organization_id, Reservation.created_at >= month))
    plans.check_limit(db, hotel.organization_id, "monthly_reservations", used)
    with tenant(db, hotel.id):
        found(db.get(Guest, data.guest_id), "Guest")
        item = Reservation(**owned(hotel), **data.model_dump(), status="pending",
                           total_amount=price(db, hotel, data), reference="WK-" + secrets.token_hex(5).upper())
        db.add(item)  # the database rejects overlapping bookings
    db.commit()
    return view(item)


@router.get("/reservations")
def reservations(status: str | None = None, limit: int = 50, offset: int = 0,
                 hotel: Hotel = Depends(require("reservations.manage")), db: Session = Depends(get_db)):
    query = select(Reservation).order_by(Reservation.check_in).limit(max(1, min(limit, 100))).offset(max(0, offset))
    if status:
        query = query.where(Reservation.status == status)
    with tenant(db, hotel.id):
        result = [view(r) for r in db.scalars(query)]
    return result


@router.patch("/reservations/{reservation_id}")
def change_stay(reservation_id: uuid.UUID, data: Stay, hotel: Hotel = Depends(BOOK), db: Session = Depends(get_db)):
    with tenant(db, hotel.id):
        item = get_reservation(db, reservation_id, "pending", "confirmed")
        if data.check_in != item.check_in and data.check_in < today(hotel):
            raise HTTPException(422, "Check-in cannot be in the past")
        item.total_amount = price(db, hotel, data)
        item.room_id, item.check_in, item.check_out = data.room_id, data.check_in, data.check_out
        if paid(db, item.id) < item.total_amount:
            item.status = "pending"
    db.commit()
    return view(item)


@router.post("/reservations/{reservation_id}/payments", status_code=201)
def record_payment(reservation_id: uuid.UUID, data: NewPayment,
                   hotel: Hotel = Depends(allowed("payments.record", "manual_payment_verification")), db: Session = Depends(get_db)):
    with tenant(db, hotel.id):
        get_reservation(db, reservation_id, "pending", "confirmed", "checked_in")
        payment = Payment(**owned(hotel), reservation_id=reservation_id, amount=data.amount_kobo,
                          method=data.method, reference=f"{hotel.id.hex}:{data.reference.strip().upper()}")
        db.add(payment)
    db.commit()
    return payment_view(payment)


@router.post("/reservations/{reservation_id}/{action}")
def move(reservation_id: uuid.UUID, action: Literal["approve", "confirm", "check-in", "check-out", "cancel"],
         hotel: Hotel = Depends(require("reservations.manage")), user: User = Depends(current_user),
         db: Session = Depends(get_db)):
    before = {"approve": ["enquiry"], "confirm": ["pending"], "check-in": ["confirmed"], "check-out": ["checked_in"],
              "cancel": ["enquiry", "pending", "confirmed"]}
    after = {"approve": "pending", "confirm": "confirmed", "check-in": "checked_in", "check-out": "checked_out", "cancel": "cancelled"}
    with tenant(db, hotel.id):
        item = get_reservation(db, reservation_id, *before[action])
        if action == "confirm" and paid(db, item.id) < item.total_amount:
            raise HTTPException(409, "Verified payments do not cover the total yet")
        if action == "check-in":
            room = db.get(Room, item.room_id, with_for_update=True)
            if not item.check_in <= today(hotel) < item.check_out:
                raise HTTPException(409, "Today is outside the booked dates")
            if room.status != "available":
                raise HTTPException(409, f"The room is {room.status}")
            room.status = "occupied"
        if action == "check-out":
            db.get(Room, item.room_id, with_for_update=True).status = "dirty"
        item.status = after[action]
    if action == "check-out":
        after_checkout(db, hotel, item.room_id, user)
    log(db, hotel, user, "reservation." + action, item.id)
    db.commit()
    return view(item)


@router.post("/payments/{payment_id}/{decision}")
def decide(payment_id: uuid.UUID, decision: Literal["verify", "reject"], hotel: Hotel = Depends(VERIFY),
           user: User = Depends(current_user), db: Session = Depends(get_db)):
    with tenant(db, hotel.id):
        payment = found(db.get(Payment, payment_id, with_for_update=True), "Payment")
        if payment.status != "unverified":
            raise HTTPException(409, f"This payment is already {payment.status}")
        payment.status = "verified" if decision == "verify" else "rejected"
        payment.verified_by = user.id
        payment.verified_at = datetime.now(ZoneInfo("UTC"))
    log(db, hotel, user, "payment." + decision, payment.id)
    db.commit()
    return payment_view(payment)


@router.get("/reservations/{reservation_id}/ticket")
def ticket(reservation_id: uuid.UUID, hotel: Hotel = Depends(allowed("reservations.manage", "reservation_tickets")),
           db: Session = Depends(get_db)):
    with tenant(db, hotel.id):
        item = get_reservation(db, reservation_id, "confirmed", "checked_in", "checked_out")
        result = {**view(item), "hotel": hotel.name, "guest": db.get(Guest, item.guest_id).full_name,
                  "room": db.get(Room, item.room_id).number, "paid_kobo": int(paid(db, item.id))}
    return result
