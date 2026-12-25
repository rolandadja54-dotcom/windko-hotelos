from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from app.modules import auth, hotels

app = FastAPI(title="Windko HotelOS")
app.include_router(auth.router)
app.include_router(hotels.router)


@app.exception_handler(IntegrityError)
def conflict(request: Request, error: IntegrityError):
    return JSONResponse({"detail": "That record already exists or conflicts with another"}, status_code=409)
