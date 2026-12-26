"""Rule-based replies. An AI model can later replace the intent matching."""
import re
import secrets
from datetime import datetime
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from sqlalchemy import func, select, text as sql
from app.core import plans
from app.core.tenant import tenant
from app.models.housekeeping import Notification
from app.models.operations import Guest, Reservation, Room, RoomCategory
from app.models.whatsapp import Conversation, Faq, Message
from app.modules.housekeeping import staff_roles
from app.modules.team import problem_category, reporter

MENU = "Reply ROOMS for prices, BOOK to request a booking, or STAFF to speak to a person."
HANDOVER = "A member of our team will reply to you shortly."


def money(hotel, kobo):
    return f"{hotel.currency} {kobo / 100:,.0f}"


def parse_date(text):
    for pattern in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(text.strip(), pattern).date()
        except ValueError:
            pass


def free_rooms(db, check_in, check_out):
    """One free room per category."""
    busy = select(Reservation.room_id).where(Reservation.status.in_(["pending", "confirmed", "checked_in"]),
                                             Reservation.check_in < check_out, Reservation.check_out > check_in)
    rows = db.execute(select(Room, RoomCategory).join(RoomCategory, RoomCategory.id == Room.category_id).where(
        Room.id.not_in(busy), Room.status != "out_of_service").order_by(RoomCategory.nightly_price, Room.number))
    result = {}
    for room, category in rows:
        result.setdefault(category.id, (room, category))
    return list(result.values())


def booking_step(db, hotel, chat, phone, text, can_book):
    state = dict(chat.state)
    step = state["step"]
    today = datetime.now(ZoneInfo(hotel.timezone)).date()
    if step in ("check_in", "check_out"):
        day = parse_date(text)
        if not day or day < today:
            return "Please send a future date like 25/01/2027.", state
        if step == "check_in":
            return "And your check-out date?", {"step": "check_out", "check_in": str(day)}
        start = parse_date(state["check_in"])
        if not 1 <= (day - start).days <= 365:
            return "Check-out must be after check-in. Please send it again.", state
        options = free_rooms(db, start, day)
        if not options:
            return "Sorry, nothing is free for those dates. Reply BOOK to try other dates.", {}
        lines = [f"{i}. {c.name}: {money(hotel, c.nightly_price)} per night" for i, (_, c) in enumerate(options, 1)]
        return "Available rooms:\n" + "\n".join(lines) + "\nReply with a number.", {
            **state, "step": "room", "check_out": str(day), "options": [str(r.id) for r, _ in options]}
    if step == "room":
        if not re.fullmatch(r"[0-9]{1,2}", text) or not 1 <= int(text) <= len(state["options"]):
            return "Please reply with one of the numbers in the list.", state
        return "What is your full name?", {**state, "step": "name", "room_id": state["options"][int(text) - 1]}
    if len(text) < 2:
        return "Please send your full name.", state
    if not can_book:
        chat.needs_human = True
        return HANDOVER, {}
    guest = db.scalar(select(Guest).where(Guest.phone == phone))
    if not guest:
        guest = Guest(organization_id=hotel.organization_id, hotel_id=hotel.id, phone=phone, full_name=text[:120])
        db.add(guest)
        db.flush()
    start, end = parse_date(state["check_in"]), parse_date(state["check_out"])
    room = db.get(Room, state["room_id"])
    price = db.get(RoomCategory, room.category_id).nightly_price * (end - start).days
    reference = "WK-" + secrets.token_hex(5).upper()
    db.add(Reservation(organization_id=hotel.organization_id, hotel_id=hotel.id, guest_id=guest.id, room_id=room.id,
                       check_in=start, check_out=end, status="enquiry", total_amount=price, reference=reference))
    return (f"Thank you. Your request {reference} is for {money(hotel, price)}. "
            "It is not confirmed yet. Our staff will contact you."), {}


def answer(db, hotel, chat, phone, text, can_book):
    words = set(re.findall(r"[a-z]+", text.lower()))
    if words & {"staff", "human", "agent", "complaint", "complain"}:
        chat.needs_human = True
        return HANDOVER, {}
    if words & {"menu", "cancel", "hi", "hello"}:
        return f"Welcome to {hotel.name}. {MENU}", {}
    if chat.state.get("step"):
        return booking_step(db, hotel, chat, phone, text.strip(), can_book)
    for faq in db.scalars(select(Faq)):
        if words & {k.strip().lower() for k in faq.keywords.split(",")}:
            return faq.answer, {}
    if words & {"book", "booking", "reserve", "reservation"}:
        return "What date will you check in? (example 25/01/2027)", {"step": "check_in"}
    if words & {"room", "rooms", "price", "prices", "rate", "rates"}:
        rows = db.scalars(select(RoomCategory).order_by(RoomCategory.nightly_price))
        lines = [f"{c.name}: {money(hotel, c.nightly_price)} per night, up to {c.capacity} guests" for c in rows]
        return "\n".join(lines + ["Reply BOOK to request a booking."]) if lines else HANDOVER, {}
    unknown = chat.state.get("unknown", 0) + 1
    if unknown >= 2:
        chat.needs_human = True
        return HANDOVER, {}
    return "Sorry, I did not understand. " + MENU, {"unknown": unknown}


def handle(db, hotel, phone, text, provider_id=None):
    """Stores the message and returns the reply, or None if nothing should be sent."""
    staff = [i for i, (_, role) in staff_roles(db, hotel).items() if role in ("owner", "manager", "receptionist")]
    month = datetime.now(ZoneInfo(hotel.timezone)).date().replace(day=1)
    used = db.scalar(select(func.count()).select_from(Reservation).where(
        Reservation.organization_id == hotel.organization_id, Reservation.created_at >= month))
    try:
        plans.check_limit(db, hotel.organization_id, "monthly_reservations", used)
        can_book = "booking_enquiries" in plans.features(db, hotel.organization_id)
    except HTTPException:
        can_book = False
    ids = {"organization_id": hotel.organization_id, "hotel_id": hotel.id}
    report = reporter(db, hotel, phone, staff_roles(db, hotel))
    reply = None
    with tenant(db, hotel.id):
        if provider_id and db.scalar(select(Message.id).where(Message.provider_id == provider_id)):
            chat = None  # Meta delivered this message twice
        else:
            chat = db.scalar(select(Conversation).where(Conversation.phone == phone).with_for_update())
            if not chat:
                chat = Conversation(**ids, phone=phone, state={})
                db.add(chat)
                db.flush()
            db.add(Message(**ids, conversation_id=chat.id, direction="in", body=text[:2000], provider_id=provider_id))
        if chat and not chat.needs_human:
            category = problem_category(text) if report and not chat.state.get("step") else None
            if category:
                reply, chat.state = report(category, text[:1500])
            elif chat.state.get("step") == "ident":
                db.execute(sql("UPDATE complaints SET description = description || :d, "
                               "room_label = COALESCE(room_label, :r) WHERE id = :i"),
                           {"d": " | Guest says: " + text[:200], "r": text[:60], "i": chat.state["complaint"]})
                reply, chat.state = "Thank you. Our team has your details.", {}
            else:
                reply, chat.state = answer(db, hotel, chat, phone, text[:500], can_book)
            db.add(Message(**ids, conversation_id=chat.id, direction="out", body=reply))
            if chat.needs_human or (not chat.state and "not confirmed yet" in reply):
                for user_id in staff:
                    db.add(Notification(**ids, user_id=user_id, message=f"WhatsApp {phone} needs your attention"))
    db.commit()
    return reply
