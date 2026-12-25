import uuid
from datetime import datetime, timezone
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session
from app.core import plans
from app.core.deps import current_user, get_db, require
from app.core.guard import allowed, found, owned
from app.core.tenant import tenant
from app.models.access import HotelMembership, Role, User
from app.models.housekeeping import HousekeepingTask, Notification
from app.models.operations import Room
from app.models.tenancy import Hotel

router = APIRouter(prefix="/api/hotels/{hotel_id}", tags=["housekeeping and notifications"])
MANAGE = allowed("housekeeping.manage", "manual_housekeeping_notifications")
WORK = allowed("housekeeping.work", "manual_housekeeping_notifications")


class NewTask(BaseModel):
    room_id: uuid.UUID
    assigned_to: uuid.UUID | None = None
    note: str | None = Field(default=None, max_length=500)


class Assign(BaseModel):
    user_id: uuid.UUID


def view(t):
    return {"id": t.id, "room_id": t.room_id, "assigned_to": t.assigned_to, "status": t.status, "note": t.note}


def staff_roles(db, hotel):
    query = select(User.id, User.full_name, Role.code).join(HotelMembership, HotelMembership.user_id == User.id).join(
        Role, Role.id == HotelMembership.role_id).where(HotelMembership.hotel_id == hotel.id)
    return {row.id: (row.full_name, row.code) for row in db.execute(query)}


def can_manage(db, hotel, user):
    return staff_roles(db, hotel)[user.id][1] in ("owner", "manager", "receptionist")


def check_assignee(people, user_id):
    if user_id and user_id not in people:
        raise HTTPException(422, "That person is not staff at this hotel")


def create_task(db, hotel, user, room_id, assigned_to=None, note=None):
    people = staff_roles(db, hotel)
    check_assignee(people, assigned_to)
    targets = [assigned_to] if assigned_to else [i for i, (_, role) in people.items() if role == "housekeeping"]
    with tenant(db, hotel.id):
        room = found(db.get(Room, room_id, with_for_update=True), "Room")
        if db.scalar(select(HousekeepingTask.id).where(HousekeepingTask.room_id == room.id, HousekeepingTask.status != "done")):
            raise HTTPException(409, "This room already has an unfinished task")
        task = HousekeepingTask(**owned(hotel), room_id=room.id, assigned_to=assigned_to, created_by=user.id, note=note)
        db.add(task)
        for target in targets:
            db.add(Notification(**owned(hotel), user_id=target, message=f"Room {room.number} needs cleaning"))
    return task


def after_checkout(db, hotel, room_id, user):
    """Automatic tasks are a Standard feature. An existing unfinished task is enough."""
    if "housekeeping_automation" not in plans.features(db, hotel.organization_id):
        return
    with tenant(db, hotel.id):
        exists = db.scalar(select(HousekeepingTask.id).where(
            HousekeepingTask.room_id == room_id, HousekeepingTask.status != "done"))
    if not exists:
        create_task(db, hotel, user, room_id, note="Created automatically after check-out")


@router.get("/staff")
def staff(hotel: Hotel = Depends(require("housekeeping.manage")), db: Session = Depends(get_db)):
    return [{"user_id": i, "full_name": n, "role": r} for i, (n, r) in staff_roles(db, hotel).items()]


@router.post("/tasks", status_code=201)
def add_task(data: NewTask, hotel: Hotel = Depends(MANAGE), user: User = Depends(current_user), db: Session = Depends(get_db)):
    task = create_task(db, hotel, user, **data.model_dump())
    db.commit()
    return view(task)


@router.get("/tasks")
def tasks(status: str | None = None, hotel: Hotel = Depends(require("housekeeping.work")),
          user: User = Depends(current_user), db: Session = Depends(get_db)):
    query = select(HousekeepingTask).order_by(HousekeepingTask.created_at.desc()).limit(100)
    if status:
        query = query.where(HousekeepingTask.status == status)
    if not can_manage(db, hotel, user):
        query = query.where(or_(HousekeepingTask.assigned_to == user.id, HousekeepingTask.assigned_to.is_(None)))
    with tenant(db, hotel.id):
        result = [view(t) for t in db.scalars(query)]
    return result


@router.post("/tasks/{task_id}/assign")
def assign(task_id: uuid.UUID, data: Assign, hotel: Hotel = Depends(MANAGE), db: Session = Depends(get_db)):
    check_assignee(staff_roles(db, hotel), data.user_id)
    with tenant(db, hotel.id):
        task = found(db.get(HousekeepingTask, task_id, with_for_update=True), "Task")
        if task.status == "done":
            raise HTTPException(409, "This task is finished")
        task.assigned_to = data.user_id
        db.add(Notification(**owned(hotel), user_id=data.user_id, message="A cleaning task was assigned to you"))
    db.commit()
    return view(task)


@router.post("/tasks/{task_id}/{action}")
def progress(task_id: uuid.UUID, action: Literal["start", "done"], hotel: Hotel = Depends(WORK),
             user: User = Depends(current_user), db: Session = Depends(get_db)):
    manager = can_manage(db, hotel, user)
    with tenant(db, hotel.id):
        task = found(db.get(HousekeepingTask, task_id, with_for_update=True), "Task")
        if not manager and task.assigned_to not in (None, user.id):
            raise HTTPException(403, "This task belongs to someone else")
        if task.status != {"start": "open", "done": "in_progress"}[action]:
            raise HTTPException(409, f"Not possible while the task is {task.status}")
        task.assigned_to = task.assigned_to or user.id
        task.status = "in_progress" if action == "start" else "done"
        if action == "done":
            room = db.get(Room, task.room_id, with_for_update=True)
            if room.status == "dirty":
                room.status = "available"
            db.add(Notification(**owned(hotel), user_id=task.created_by, message=f"Room {room.number} has been cleaned"))
    db.commit()
    return view(task)


@router.get("/notifications")
def notifications(hotel: Hotel = Depends(require("hotel.view")), user: User = Depends(current_user), db: Session = Depends(get_db)):
    query = select(Notification).where(Notification.user_id == user.id).order_by(Notification.created_at.desc()).limit(50)
    with tenant(db, hotel.id):
        result = [{"id": n.id, "message": n.message, "read": n.read_at is not None} for n in db.scalars(query)]
    return result


@router.post("/notifications/{notification_id}/read", status_code=204)
def read(notification_id: uuid.UUID, hotel: Hotel = Depends(require("hotel.view")),
         user: User = Depends(current_user), db: Session = Depends(get_db)):
    with tenant(db, hotel.id):
        item = db.get(Notification, notification_id)
        if not item or item.user_id != user.id:
            raise HTTPException(404, "Notification not found")
        item.read_at = datetime.now(timezone.utc)
    db.commit()
