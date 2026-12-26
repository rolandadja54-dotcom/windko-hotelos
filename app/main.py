from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from app.modules import auth, hotels, subscriptions, rooms, reservations, housekeeping, complaints, reports, whatsapp, team, board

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
app.include_router(team.router)
app.include_router(board.router)


@app.exception_handler(IntegrityError)
def conflict(request: Request, error: IntegrityError):
    return JSONResponse({"detail": "That record already exists or conflicts with another"}, status_code=409)

# Temporary test page (switch off by removing ENABLE_TEST_UI from .env)
import os
from pathlib import Path
from fastapi.responses import FileResponse

if os.getenv("ENABLE_TEST_UI") == "1":
    @app.get("/test", include_in_schema=False)
    def test_page():
        return FileResponse(Path(__file__).parent / "static" / "test.html")
