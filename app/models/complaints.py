import uuid
from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base, HotelRecord, hotel_fk, same_hotel_fk


class Complaint(HotelRecord, Base):
    __tablename__ = "complaints"
    __table_args__ = (hotel_fk(), same_hotel_fk("guest_id", "guests"), same_hotel_fk("room_id", "rooms"))
    guest_id: Mapped[uuid.UUID | None]
    room_id: Mapped[uuid.UUID | None]
    category: Mapped[str]
    priority: Mapped[str] = mapped_column(server_default="normal")
    description: Mapped[str]
    status: Mapped[str] = mapped_column(server_default="open")
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    resolution: Mapped[str | None]
