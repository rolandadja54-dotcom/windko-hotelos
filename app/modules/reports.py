from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.core.deps import get_db
from app.core.guard import allowed
from app.core.tenant import tenant
from app.models.complaints import Complaint
from app.models.operations import Payment, Reservation, Room
from app.models.tenancy import Hotel

router = APIRouter(prefix="/api/hotels/{hotel_id}/reports", tags=["reports"])


@router.get("/daily")
def daily(day: date | None = None, hotel: Hotel = Depends(allowed("reports.view", "basic_reports")),
          db: Session = Depends(get_db)):
    zone = ZoneInfo(hotel.timezone)
    day = day or datetime.now(zone).date()
    start = datetime.combine(day, time.min, zone)
    end = datetime.combine(day + timedelta(1), time.min, zone)
    stayed = ["confirmed", "checked_in", "checked_out"]

    def count(model, *where):
        return db.scalar(select(func.count()).select_from(model).where(*where))

    with tenant(db, hotel.id):
        money = db.execute(select(Payment.method, func.sum(Payment.amount)).where(
            Payment.status == "verified", Payment.verified_at >= start, Payment.verified_at < end
        ).group_by(Payment.method))
        by_method = {method: int(total) for method, total in money}
        rooms = count(Room)
        occupied = count(Reservation, Reservation.status.in_(stayed), Reservation.check_in <= day, Reservation.check_out > day)
        result = {
            "date": day, "currency": hotel.currency,
            "new_bookings": count(Reservation, Reservation.created_at >= start, Reservation.created_at < end),
            "arrivals": count(Reservation, Reservation.status.in_(stayed), Reservation.check_in == day),
            "departures": count(Reservation, Reservation.status.in_(stayed), Reservation.check_out == day),
            "rooms": rooms, "rooms_booked": occupied,
            "occupancy_percent": round(100 * occupied / rooms, 1) if rooms else 0,
            "verified_revenue_kobo": sum(by_method.values()), "revenue_by_method_kobo": by_method,
            "open_complaints_now": count(Complaint, Complaint.status != "resolved"),
        }
    return result
