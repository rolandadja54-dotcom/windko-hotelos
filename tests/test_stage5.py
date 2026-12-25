from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from test_stage3 import account, env, hotel


def test_booking_payment_and_stay(env):
    client, _ = env
    _, owner = account(client)
    _, stranger = account(client)
    base = f"/api/hotels/{hotel(client, owner)}"
    other = f"/api/hotels/{hotel(client, stranger)}"

    def post(path, body=None, status=201, headers=owner):
        response = client.post(path, json=body, headers=headers)
        assert response.status_code == status, response.text
        return response.json()

    category = post(f"{base}/room-categories", {"name": "Deluxe", "nightly_price_kobo": 2000000, "capacity": 2})
    room = post(f"{base}/rooms", {"number": "101", "category_id": category["id"]})
    guest = post(f"{base}/guests", {"full_name": "Ada Test", "phone": "+2348000000000"})
    start = datetime.now(ZoneInfo("Africa/Lagos")).date()
    stay = {"room_id": room["id"], "guest_id": guest["id"], "check_in": str(start), "check_out": str(start + timedelta(2))}
    booking = post(f"{base}/reservations", stay)
    assert booking["total_kobo"] == 4000000
    post(f"{base}/reservations", stay, status=409)  # double booking

    url = f"{base}/reservations/{booking['id']}"
    post(f"{url}/confirm", status=409)
    payment = post(f"{url}/payments", {"amount_kobo": 4000000, "method": "bank_transfer", "reference": "TRF-1"})
    post(f"{url}/confirm", status=409)  # recorded but not verified
    post(f"{other}/payments/{payment['id']}/verify", status=404, headers=stranger)
    post(f"{base}/payments/{payment['id']}/verify", status=200)
    post(f"{url}/confirm", status=200)
    assert client.get(f"{url}/ticket", headers=owner).json()["paid_kobo"] == 4000000
    assert client.get(f"{base}/rooms", headers=stranger).status_code == 404
    post(f"{url}/check-in", status=200)
    post(f"{url}/check-out", status=200)
    assert client.get(f"{base}/rooms", headers=owner).json()[0]["status"] == "dirty"
