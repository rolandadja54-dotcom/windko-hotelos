import uuid
from datetime import datetime
from sqlalchemy import DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base, Record, HotelRecord, hotel_fk, same_hotel_fk


class HousekeepingTask(HotelRecord, Base):
    __tablename__ = "housekeeping_tasks"
    __table_args__ = (hotel_fk(), same_hotel_fk("room_id", "rooms"))
    room_id: Mapped[uuid.UUID]
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(server_default="open")
    note: Mapped[str | None]


class Notification(HotelRecord, Base):
    __tablename__ = "notifications"
    __table_args__ = (hotel_fk(),)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    message: Mapped[str]
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
