from datetime import datetime, timedelta, timezone
from fastapi import Depends, HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from app.core.deps import get_db, require
from app.models.access import Feature, HotelMembership, Plan, PlanLimit, Subscription
from app.models.base import Base
from app.models.tenancy import Hotel


def active_subscription(db: Session, organization_id, lock: bool = False):
    query = select(Subscription).where(
        Subscription.organization_id == organization_id, Subscription.status.in_(["trial", "active"]),
        or_(Subscription.ends_at.is_(None), Subscription.ends_at > func.now()))
    return db.scalar(query.with_for_update() if lock else query)


def features(db: Session, organization_id) -> list[str]:
    subscription = active_subscription(db, organization_id)
    if not subscription:
        return []
    links = Base.metadata.tables["plan_features"]
    return list(db.scalars(select(Feature.code).join(links, links.c.feature_id == Feature.id)
                           .where(links.c.plan_id == subscription.plan_id).order_by(Feature.code)))


def check_feature(db: Session, organization_id, code: str):
    if code not in features(db, organization_id):
        raise HTTPException(403, {"code": "feature_not_in_plan", "feature": code})


def require_feature(code: str):
    """Use on any route: hotel = Depends(require_feature("inventory_management")).
    Checks membership and plan; add a role permission check where a role matters."""
    def check(hotel: Hotel = Depends(require("hotel.view")), db: Session = Depends(get_db)) -> Hotel:
        check_feature(db, hotel.organization_id, code)
        return hotel
    return check


def check_limit(db: Session, organization_id, code: str, used: int):
    subscription = active_subscription(db, organization_id)
    if not subscription:
        raise HTTPException(403, {"code": "no_active_subscription"})
    maximum = db.scalar(select(PlanLimit.maximum).where(
        PlanLimit.plan_id == subscription.plan_id, PlanLimit.code == code))
    if maximum is not None and used >= maximum:
        raise HTTPException(403, {"code": "limit_reached", "limit": code, "maximum": maximum})


def check_new_property(db: Session, organization_id):
    active_subscription(db, organization_id, lock=True)
    check_feature(db, organization_id, "multi_property_management")
    used = db.scalar(select(func.count()).select_from(Hotel).where(Hotel.organization_id == organization_id))
    check_limit(db, organization_id, "properties", used)


def check_staff_limit(db: Session, organization_id, new_user_id):
    active_subscription(db, organization_id, lock=True)
    people = set(db.scalars(select(HotelMembership.user_id).join(Hotel, Hotel.id == HotelMembership.hotel_id)
                            .where(Hotel.organization_id == organization_id)))
    if new_user_id not in people:
        check_limit(db, organization_id, "staff_accounts", len(people))


def start_trial(db: Session, organization_id):
    plan_id = db.scalar(select(Plan.id).where(Plan.code == "basic"))
    db.add(Subscription(organization_id=organization_id, plan_id=plan_id, status="trial",
                        ends_at=datetime.now(timezone.utc) + timedelta(days=14)))
