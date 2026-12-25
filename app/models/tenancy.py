import uuid
from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base, Record, HotelRecord, hotel_fk


class Organization(Record, Base):
    __tablename__ = "organizations"
    name: Mapped[str]


class Hotel(Record, Base):
    __tablename__ = "hotels"
    __table_args__ = (UniqueConstraint("organization_id", "id"),)
    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"))
    name: Mapped[str]
    timezone: Mapped[str] = mapped_column(server_default="Africa/Lagos")
    currency: Mapped[str] = mapped_column(server_default="NGN")


class Department(HotelRecord, Base):
    __tablename__ = "departments"
    __table_args__ = (hotel_fk(), UniqueConstraint("hotel_id", "name"), UniqueConstraint("hotel_id", "id"))
    name: Mapped[str]
