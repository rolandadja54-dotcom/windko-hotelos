import re
import uuid
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text as sql
from sqlalchemy.orm import Session
from app.core import plans
from app.core.deps import current_user, get_db, require
from app.core.guard import allowed, found, owned
from app.core.tenant import tenant
from app.integrations import whatsapp
from app.models.access import HotelMembership, Permission, Role, User
from app.models.base import Base
from app.models.complaints import Complaint
from app.models.housekeeping import Notification
from app.models.operations import Guest, Payment, Reservation
from app.models.tenancy import Hotel
from app.models.whatsapp import Conversation, Message, WhatsAppChannel
from app.modules.housekeeping import staff_roles

router = APIRouter(prefix="/api/hotels/{hotel_id}", tags=["team"])
WORK = allowed("complaints.work", "complaints")
ROUTES = {"room": "maintenance", "cleanliness": "housekeeping", "noise": "receptionist",
          "billing": "accountant", "food": "manager", "staff": "manager", "other": "receptionist"}
KEYWORDS = {"cleanliness": {"dirty", "towel", "towels"}, "noise": {"noise", "noisy"},
            "billing": {"bill", "charged", "overcharged", "refund"}, "food": {"food", "meal"}, "staff": {"rude"},
            "room": {"broken", "leaking", "faulty", "ac", "light", "water"}}
TRIGGERS = {"complaint", "complain", "broken", "leaking", "faulty", "dirty", "noisy", "noise", "rude", "overcharged"}


def problem_category(text: str):
    words = set(re.findall(r"[a-z]+", text.lower()))
    if not (words & TRIGGERS or "not working" in text.lower()):
        return None
    return next((name for name, keys in KEYWORDS.items() if words & keys), "room" if "not working" in text.lower() else "other")


def route(db, hotel, item, people):
    """Call inside tenant(). Gives the complaint to the least busy person in the right role."""
    for role in (ROUTES[item.category], "manager", "owner"):
        candidates = [i for i, (_, r) in people.items() if r == role]
        if candidates:
            break
    else:
        return
    load = {i: db.scalar(select(func.count()).select_from(Complaint).where(
        Complaint.assigned_to == i, Complaint.status != "resolved")) for i in candidates}
    item.assigned_to = min(candidates, key=load.get)
    db.add(Notification(**owned(hotel), user_id=item.assigned_to, message=f"{item.category.title()} complaint assigned to you"))


def reporter(db, hotel, phone, people):
    """Returns a function that files a guest's WhatsApp complaint, or None if the plan lacks it."""
    if not {"complaints", "complaint_automation"} <= set(plans.features(db, hotel.organization_id)):
        return None

    def report(category, text):
        guest = db.scalar(select(Guest).where(Guest.phone == phone))
        room_id = guest and db.scalar(select(Reservation.room_id).where(
            Reservation.guest_id == guest.id, Reservation.status == "checked_in").limit(1))
        item = Complaint(**owned(hotel), guest_id=guest.id if guest else None, room_id=room_id,
                         category=category, description=f"{text} (WhatsApp {phone})")
        db.add(item)
        route(db, hotel, item, people)
        db.flush()
        if room_id:
            return "Sorry about that. I have sent this to our team, and we will update you.", {}
        return "Sorry about that. Please reply with your room number and name.", {"step": "ident", "complaint": str(item.id)}
    return report


def view(c):
    return {"id": c.id, "category": c.category, "priority": c.priority, "description": c.description, "status": c.status}


@router.get("/me")
def me(hotel: Hotel = Depends(require("hotel.view")), user: User = Depends(current_user), db: Session = Depends(get_db)):
    role_id = db.scalar(select(HotelMembership.role_id).where(
        HotelMembership.user_id == user.id, HotelMembership.hotel_id == hotel.id))
    links = Base.metadata.tables["role_permissions"]
    codes = db.scalars(select(Permission.code).join(links, links.c.permission_id == Permission.id).where(links.c.role_id == role_id))
    return {"role": db.get(Role, role_id).code, "permissions": sorted(codes), "is_super_admin": user.is_super_admin}


@router.get("/payments")
def payments(status: str = "unverified", hotel: Hotel = Depends(allowed("payments.verify", "manual_payment_verification")),
             db: Session = Depends(get_db)):
    query = select(Payment, Reservation.reference, Guest.full_name).join(
        Reservation, Reservation.id == Payment.reservation_id).join(Guest, Guest.id == Reservation.guest_id).where(
        Payment.status == status).order_by(Payment.created_at).limit(100)
    with tenant(db, hotel.id):
        result = [{"id": p.id, "booking": ref, "guest": name, "amount_kobo": p.amount, "method": p.method}
                  for p, ref, name in db.execute(query)]
    return result


@router.get("/complaints/mine")
def mine(hotel: Hotel = Depends(WORK), user: User = Depends(current_user), db: Session = Depends(get_db)):
    query = select(Complaint).where(Complaint.assigned_to == user.id, Complaint.status != "resolved").order_by(Complaint.created_at)
    with tenant(db, hotel.id):
        result = [view(c) for c in db.scalars(query)]
    return result


class Resolution(BaseModel):
    resolution: str = Field(min_length=2, max_length=2000)


@router.post("/complaints/{complaint_id}/resolve")
def resolve(complaint_id: uuid.UUID, data: Resolution, jobs: BackgroundTasks, hotel: Hotel = Depends(WORK),
            user: User = Depends(current_user), db: Session = Depends(get_db)):
    manager = staff_roles(db, hotel)[user.id][1] in ("owner", "manager", "receptionist")
    channel = db.scalar(select(WhatsAppChannel).where(WhatsAppChannel.hotel_id == hotel.id))
    phone, text = None, "Your reported problem has been resolved. Please tell us if it continues."
    with tenant(db, hotel.id):
        item = found(db.get(Complaint, complaint_id, with_for_update=True), "Complaint")
        if not manager and item.assigned_to != user.id:
            raise HTTPException(403, "This complaint is assigned to someone else")
        if item.status == "resolved":
            raise HTTPException(409, "Already resolved")
        item.status, item.resolution = "resolved", data.resolution
        db.flush()
        db.execute(sql("UPDATE complaints SET resolved_by = :u WHERE id = :i"), {"u": user.id, "i": item.id})
        if item.guest_id:
            phone = db.get(Guest, item.guest_id).phone
            chat = db.scalar(select(Conversation).where(Conversation.phone == phone))
            if chat and channel:
                db.add(Message(**owned(hotel), conversation_id=chat.id, direction="out", body=text))
                jobs.add_task(whatsapp.send, channel.phone_number_id, phone.lstrip("+"), text)
        db.flush()
        result = view(item)
    db.commit()
    return result
