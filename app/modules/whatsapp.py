import hmac
import json
import os
import uuid
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core import plans
from app.core.deps import current_user, get_db
from app.core.guard import allowed, found, owned
from app.core.tenant import tenant
from app.integrations import whatsapp
from app.models.access import User
from app.models.tenancy import Hotel
from app.models.whatsapp import Conversation, Faq, Message, WhatsAppChannel
from app.modules.assistant import handle

router = APIRouter(tags=["whatsapp"])
BASE = "/api/hotels/{hotel_id}/whatsapp"
MANAGE = allowed("whatsapp.manage", "whatsapp_assistant")


class Text(BaseModel):
    phone: str = Field(pattern=r"^\+[0-9]{7,15}$")
    message: str = Field(min_length=1, max_length=2000)


class NewFaq(BaseModel):
    keywords: str = Field(min_length=2, max_length=200, description="Comma-separated words, e.g. wifi,internet")
    answer: str = Field(min_length=2, max_length=1000)


class Reply(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


class Channel(BaseModel):
    phone_number_id: str = Field(pattern=r"^[0-9]{5,30}$")


async def raw_body(request: Request) -> bytes:
    return await request.body()


@router.get("/webhooks/whatsapp")
def verify(request: Request):
    query, token = request.query_params, os.getenv("WHATSAPP_VERIFY_TOKEN", "")
    if not token or not hmac.compare_digest(query.get("hub.verify_token", "").encode(), token.encode()):
        raise HTTPException(403, "Wrong verify token")
    return Response(query.get("hub.challenge", ""), media_type="text/plain")


@router.post("/webhooks/whatsapp")
def receive(request: Request, jobs: BackgroundTasks, body: bytes = Depends(raw_body), db: Session = Depends(get_db)):
    if not whatsapp.valid_signature(body, request.headers.get("x-hub-signature-256", "")):
        raise HTTPException(403, "Bad signature")
    for entry in json.loads(body).get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            number_id = value.get("metadata", {}).get("phone_number_id")
            channel = db.scalar(select(WhatsAppChannel).where(WhatsAppChannel.phone_number_id == number_id))
            if not channel:
                continue
            hotel = db.get(Hotel, channel.hotel_id)
            if "whatsapp_assistant" not in plans.features(db, hotel.organization_id):
                continue
            for item in value.get("messages", []):
                if item.get("type") != "text":
                    jobs.add_task(whatsapp.send, number_id, item["from"], "Please send a text message.")
                    continue
                reply = handle(db, hotel, "+" + item["from"], item["text"]["body"], item["id"])
                if reply:
                    jobs.add_task(whatsapp.send, number_id, item["from"], reply)
    return {"received": True}


@router.put("/api/admin/hotels/{hotel_id}/whatsapp-channel")
def link_channel(hotel_id: uuid.UUID, data: Channel, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not user.is_super_admin:
        raise HTTPException(403, "Super admin only")
    hotel = found(db.get(Hotel, hotel_id), "Hotel")
    channel = db.scalar(select(WhatsAppChannel).where(WhatsAppChannel.hotel_id == hotel.id))
    if not channel:
        channel = WhatsAppChannel(**owned(hotel))
        db.add(channel)
    channel.phone_number_id = data.phone_number_id
    db.commit()
    return {"phone_number_id": data.phone_number_id}


@router.post(BASE + "/simulate")
def simulate(data: Text, hotel: Hotel = Depends(MANAGE), db: Session = Depends(get_db)):
    return {"reply": handle(db, hotel, data.phone, data.message)}


@router.post(BASE + "/faqs", status_code=201)
def add_faq(data: NewFaq, hotel: Hotel = Depends(MANAGE), db: Session = Depends(get_db)):
    with tenant(db, hotel.id):
        item = Faq(**owned(hotel), **data.model_dump())
        db.add(item)
    db.commit()
    return {"id": item.id}


@router.get(BASE + "/conversations")
def conversations(hotel: Hotel = Depends(MANAGE), db: Session = Depends(get_db)):
    with tenant(db, hotel.id):
        query = select(Conversation).order_by(Conversation.needs_human.desc(), Conversation.created_at.desc()).limit(100)
        result = [{"id": c.id, "phone": c.phone, "needs_human": c.needs_human} for c in db.scalars(query)]
    return result


@router.get(BASE + "/conversations/{conversation_id}/messages")
def messages(conversation_id: uuid.UUID, hotel: Hotel = Depends(MANAGE), db: Session = Depends(get_db)):
    with tenant(db, hotel.id):
        found(db.get(Conversation, conversation_id), "Conversation")
        query = select(Message).where(Message.conversation_id == conversation_id).order_by(Message.created_at.desc()).limit(100)
        result = [{"direction": m.direction, "body": m.body, "at": m.created_at} for m in db.scalars(query)]
    return result[::-1]


@router.post(BASE + "/conversations/{conversation_id}/reply")
def staff_reply(conversation_id: uuid.UUID, data: Reply, jobs: BackgroundTasks,
                hotel: Hotel = Depends(MANAGE), db: Session = Depends(get_db)):
    channel = db.scalar(select(WhatsAppChannel).where(WhatsAppChannel.hotel_id == hotel.id))
    with tenant(db, hotel.id):
        chat = found(db.get(Conversation, conversation_id), "Conversation")
        chat.needs_human = True
        phone = chat.phone
        db.add(Message(**owned(hotel), conversation_id=chat.id, direction="out", body=data.message))
    db.commit()
    if channel:
        jobs.add_task(whatsapp.send, channel.phone_number_id, phone.lstrip("+"), data.message)
    return {"queued": bool(channel)}


@router.post(BASE + "/conversations/{conversation_id}/release", status_code=204)
def release(conversation_id: uuid.UUID, hotel: Hotel = Depends(MANAGE), db: Session = Depends(get_db)):
    with tenant(db, hotel.id):
        chat = found(db.get(Conversation, conversation_id), "Conversation")
        chat.needs_human, chat.state = False, {}
    db.commit()
