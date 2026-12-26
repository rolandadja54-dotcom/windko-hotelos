import uuid
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.core import plans
from app.core.deps import current_user, get_db, require
from app.core.guard import allowed
from app.core.tenant import tenant
from app.models.access import User
from app.models.tenancy import Hotel
from app.modules.housekeeping import staff_roles

router = APIRouter(prefix="/api", tags=["board and sign-up"])
Department = Literal["receptionist", "housekeeping", "maintenance", "accountant", "manager"]


class Join(BaseModel):
    code: str = Field(min_length=4, max_length=20)
    phone: str = Field(pattern=r"^\+?[0-9]{7,15}$")
    role: Department


def rows(db, sql, **values):
    return [dict(r) for r in db.execute(text(sql), values).mappings()]


@router.post("/join", status_code=201)
def join(data: Join, user: User = Depends(current_user), db: Session = Depends(get_db)):
    found = rows(db, "SELECT id FROM hotels WHERE join_code = :c", c=data.code.strip().upper())
    if not found:
        raise HTTPException(404, "That hotel code is not correct")
    values = {"h": found[0]["id"], "u": user.id}
    if rows(db, "SELECT 1 FROM hotel_memberships WHERE hotel_id = :h AND user_id = :u", **values):
        raise HTTPException(409, "You already belong to this hotel")
    db.execute(text("""INSERT INTO join_requests (hotel_id, user_id, phone, role) VALUES (:h, :u, :p, :r)
        ON CONFLICT (hotel_id, user_id) DO UPDATE SET phone = :p, role = :r, status = 'pending'"""),
               {**values, "p": data.phone, "r": data.role})
    db.commit()
    return {"status": "pending"}


@router.get("/join/mine")
def my_requests(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return rows(db, """SELECT h.name AS hotel, j.role, j.status FROM join_requests j
        JOIN hotels h ON h.id = j.hotel_id WHERE j.user_id = :u""", u=user.id)


@router.get("/hotels/{hotel_id}/join-requests")
def requests(hotel: Hotel = Depends(require("staff.manage")), db: Session = Depends(get_db)):
    return {"code": rows(db, "SELECT join_code FROM hotels WHERE id = :h", h=hotel.id)[0]["join_code"],
            "requests": rows(db, """SELECT j.id, u.full_name AS name, u.email, j.phone, j.role, j.status
                FROM join_requests j JOIN users u ON u.id = j.user_id WHERE j.hotel_id = :h
                ORDER BY (j.status <> 'pending'), j.created_at DESC""", h=hotel.id)}


@router.post("/hotels/{hotel_id}/join-requests/{request_id}/{decision}")
def decide(request_id: uuid.UUID, decision: Literal["approve", "reject"], hotel: Hotel = Depends(require("staff.manage")),
           user: User = Depends(current_user), db: Session = Depends(get_db)):
    found = rows(db, """SELECT user_id, role FROM join_requests
        WHERE id = :i AND hotel_id = :h AND status = 'pending' FOR UPDATE""", i=request_id, h=hotel.id)
    if not found:
        raise HTTPException(404, "No pending request found")
    if decision == "approve":
        plans.check_staff_limit(db, hotel.organization_id, found[0]["user_id"])
        db.execute(text("""INSERT INTO hotel_memberships (user_id, hotel_id, role_id)
            SELECT :u, :h, id FROM roles WHERE code = :r"""), {"u": found[0]["user_id"], "h": hotel.id, "r": found[0]["role"]})
    status = "approved" if decision == "approve" else "rejected"
    db.execute(text("UPDATE join_requests SET status = :s, decided_by = :u WHERE id = :i"),
               {"s": status, "u": user.id, "i": request_id})
    db.commit()
    return {"status": status}


def complaint_rows(db, hotel, only=None):
    """Complaints with room, guest and staff names."""
    people = staff_roles(db, hotel)
    name = lambda i: people[i][0] if i in people else None
    with tenant(db, hotel.id):
        result = rows(db, """SELECT id, category, priority, description, status, assigned_to, resolved_by, resolution,
            room_label AS room, reporter_name AS occupant, reporter_phone AS phone, created_at, resolved_at
            FROM complaints WHERE (CAST(:only AS uuid) IS NULL OR assigned_to = CAST(:only AS uuid))
            ORDER BY (status = 'resolved'), created_at DESC LIMIT 300""", only=only)
    for item in result:
        item["assignee"] = name(item["assigned_to"])
        item["done_by"] = name(item["resolved_by"])
    return result


@router.get("/hotels/{hotel_id}/board")
def board(mine: bool = False, hotel: Hotel = Depends(allowed("complaints.work", "complaints")),
          user: User = Depends(current_user), db: Session = Depends(get_db)):
    sees_all = staff_roles(db, hotel)[user.id][1] in ("owner", "manager", "receptionist")
    return complaint_rows(db, hotel, user.id if mine or not sees_all else None)


@router.get("/hotels/{hotel_id}/overview")
def overview(hotel: Hotel = Depends(require("reports.view")), db: Session = Depends(get_db)):
    people = staff_roles(db, hotel)
    waiting = rows(db, "SELECT count(*) AS n FROM join_requests WHERE hotel_id = :h AND status = 'pending'", h=hotel.id)
    with tenant(db, hotel.id):
        counts = rows(db, """SELECT assigned_to, status = 'resolved' AS done,
            status = 'open' AND created_at < now() - interval '1 hour' AS late, count(*) AS n
            FROM complaints GROUP BY 1, 2, 3""")
    departments = []
    for role in ["receptionist", "housekeeping", "maintenance", "accountant", "manager"]:
        members = {i for i, (_, r) in people.items() if r == role}
        mine = [c for c in counts if c["assigned_to"] in members]
        departments.append({"name": role, "staff": len(members), "open": sum(c["n"] for c in mine if not c["done"]),
                            "done": sum(c["n"] for c in mine if c["done"])})
    return {"open": sum(c["n"] for c in counts if not c["done"]), "done": sum(c["n"] for c in counts if c["done"]),
            "late": sum(c["n"] for c in counts if c["late"]), "requests": waiting[0]["n"], "departments": departments}
