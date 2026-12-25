import uuid
from datetime import date, datetime
from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base, Record, HotelRecord, hotel_fk, same_hotel_fk

# Money is stored in the smallest unit (kobo).


class RoomCategory(HotelRecord, Base):
    __tablename__ = "room_categories"
    __table_args__ = (hotel_fk(), UniqueConstraint("hotel_id", "id"), UniqueConstraint("hotel_id", "name"),
                      CheckConstraint("nightly_price >= 0", name="price"))
    name: Mapped[str]
    nightly_price: Mapped[int] = mapped_column(BigInteger)
    capacity: Mapped[int]


class Room(HotelRecord, Base):
    __tablename__ = "rooms"
    __table_args__ = (hotel_fk(), same_hotel_fk("category_id", "room_categories"),
                      UniqueConstraint("hotel_id", "id"), UniqueConstraint("hotel_id", "number"))
    category_id: Mapped[uuid.UUID]
    number: Mapped[str]
    status: Mapped[str] = mapped_column(server_default="available")


class Guest(HotelRecord, Base):
    __tablename__ = "guests"
    __table_args__ = (hotel_fk(), UniqueConstraint("hotel_id", "id"), UniqueConstraint("hotel_id", "phone"))
    full_name: Mapped[str]
    phone: Mapped[str]
    email: Mapped[str | None]
    marketing_consent: Mapped[bool] = mapped_column(server_default="false")


class Reservation(HotelRecord, Base):
    __tablename__ = "reservations"
    __table_args__ = (hotel_fk(), same_hotel_fk("room_id", "rooms"), same_hotel_fk("guest_id", "guests"),
                      UniqueConstraint("hotel_id", "id"), CheckConstraint("check_out > check_in", name="dates"),
                      CheckConstraint("status in ('enquiry','pending','confirmed','checked_in','checked_out','cancelled')", name="status"))
    reference: Mapped[str] = mapped_column(unique=True)
    guest_id: Mapped[uuid.UUID]
    room_id: Mapped[uuid.UUID]
    check_in: Mapped[date]
    check_out: Mapped[date]
    status: Mapped[str] = mapped_column(server_default="enquiry")
    total_amount: Mapped[int] = mapped_column(BigInteger)


class Payment(HotelRecord, Base):
    __tablename__ = "payments"
    __table_args__ = (hotel_fk(), same_hotel_fk("reservation_id", "reservations"),
                      CheckConstraint("amount > 0", name="amount"))
    reservation_id: Mapped[uuid.UUID]
    reference: Mapped[str] = mapped_column(unique=True)
    amount: Mapped[int] = mapped_column(BigInteger)
    method: Mapped[str]
    status: Mapped[str] = mapped_column(server_default="unverified")
    verified_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PaymentEvent(Record, Base):
    __tablename__ = "payment_events"
    __table_args__ = (UniqueConstraint("provider", "event_id"),)
    provider: Mapped[str]
    event_id: Mapped[str]
    payload: Mapped[dict] = mapped_column(JSONB)


class AuditLog(Record, Base):
    __tablename__ = "audit_logs"
    organization_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("organizations.id"), index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str]
    details: Mapped[dict | None] = mapped_column(JSONB)
