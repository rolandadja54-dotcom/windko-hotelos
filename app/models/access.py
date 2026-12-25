import uuid
from datetime import datetime
from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, ForeignKeyConstraint, Table, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base, Record


class User(Record, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]
    full_name: Mapped[str]
    is_active: Mapped[bool] = mapped_column(server_default="true")
    is_super_admin: Mapped[bool] = mapped_column(server_default="false")


class Role(Record, Base):
    __tablename__ = "roles"
    code: Mapped[str] = mapped_column(unique=True)


class Permission(Record, Base):
    __tablename__ = "permissions"
    code: Mapped[str] = mapped_column(unique=True)


Table("role_permissions", Base.metadata,
      Column("role_id", ForeignKey("roles.id"), primary_key=True),
      Column("permission_id", ForeignKey("permissions.id"), primary_key=True))


class HotelMembership(Record, Base):
    __tablename__ = "hotel_memberships"
    __table_args__ = (UniqueConstraint("user_id", "hotel_id"),
                      ForeignKeyConstraint(["hotel_id", "department_id"], ["departments.hotel_id", "departments.id"]))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    hotel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hotels.id"))
    role_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("roles.id"))
    department_id: Mapped[uuid.UUID | None]


class Plan(Record, Base):
    __tablename__ = "plans"
    code: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]


class Feature(Record, Base):
    __tablename__ = "features"
    code: Mapped[str] = mapped_column(unique=True)


Table("plan_features", Base.metadata,
      Column("plan_id", ForeignKey("plans.id"), primary_key=True),
      Column("feature_id", ForeignKey("features.id"), primary_key=True))


class PlanLimit(Record, Base):
    __tablename__ = "plan_limits"
    __table_args__ = (UniqueConstraint("plan_id", "code"),)
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plans.id"))
    code: Mapped[str]
    maximum: Mapped[int]


class Subscription(Record, Base):
    __tablename__ = "subscriptions"
    __table_args__ = (CheckConstraint("status in ('trial','active','past_due','cancelled')", name="status"),)
    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), unique=True)
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plans.id"))
    status: Mapped[str]
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
