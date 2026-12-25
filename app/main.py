from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from app.modules import auth, hotels, subscriptions, rooms, reservations, housekeeping, complaints, reports, whatsapp

app = FastAPI(title="Windko HotelOS")
app.include_router(auth.router)
app.include_router(hotels.router)
app.include_router(subscriptions.router)
app.include_router(rooms.router)
app.include_router(reservations.router)
app.include_router(housekeeping.router)
app.include_router(complaints.router)
app.include_router(reports.router)
app.include_router(whatsapp.router)


@app.exception_handler(IntegrityError)
def conflict(request: Request, error: IntegrityError):
    return JSONResponse({"detail": "That record already exists or conflicts with another"}, status_code=409)
