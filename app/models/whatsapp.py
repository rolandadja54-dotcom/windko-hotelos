import uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base, HotelRecord, hotel_fk


class WhatsAppChannel(HotelRecord, Base):
    __tablename__ = "whatsapp_channels"
    __table_args__ = (hotel_fk(),)
    phone_number_id: Mapped[str] = mapped_column(unique=True)


class Faq(HotelRecord, Base):
    __tablename__ = "faqs"
    __table_args__ = (hotel_fk(),)
    keywords: Mapped[str]
    answer: Mapped[str]


class Conversation(HotelRecord, Base):
    __tablename__ = "conversations"
    __table_args__ = (hotel_fk(),)
    phone: Mapped[str]
    state: Mapped[dict] = mapped_column(JSONB, server_default="{}")
    needs_human: Mapped[bool] = mapped_column(server_default="false")


class Message(HotelRecord, Base):
    __tablename__ = "messages"
    __table_args__ = (hotel_fk(),)
    conversation_id: Mapped[uuid.UUID]
    direction: Mapped[str]
    body: Mapped[str]
    provider_id: Mapped[str | None] = mapped_column(unique=True)
