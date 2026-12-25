from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from test_stage3 import account, env, hotel
from test_stage4 import admin


def setup(client, owner):
    base = f"/api/hotels/{hotel(client, owner)}"
    category = client.post(f"{base}/room-categories", headers=owner,
                           json={"name": "Standard", "nightly_price_kobo": 1000, "capacity": 2}).json()
    room = client.post(f"{base}/rooms", headers=owner, json={"number": "1", "category_id": category["id"]}).json()
    return base, room["id"]


def test_housekeeper_cleans_a_room(env):
    client, _ = env
    _, owner = account(client)
    email, cleaner = account(client)
    base, room = setup(client, owner)
    client.post(f"{base}/staff", json={"email": email, "role": "housekeeping"}, headers=owner)
    client.patch(f"{base}/rooms/{room}/status", json={"status": "dirty"}, headers=owner)
    task = client.post(f"{base}/tasks", json={"room_id": room}, headers=owner).json()
    assert len(client.get(f"{base}/notifications", headers=cleaner).json()) == 1
    for action in ["start", "done"]:
        assert client.post(f"{base}/tasks/{task['id']}/{action}", headers=cleaner).status_code == 200
    assert client.get(f"{base}/rooms", headers=owner).json()[0]["status"] == "available"
    _, stranger = account(client)
    assert client.get(f"{base}/tasks", headers=stranger).status_code == 404


def test_standard_creates_task_after_checkout(env):
    client, session = env
    boss = admin(client, session)
    _, owner = account(client)
    base, room = setup(client, owner)
    hotel_id = base.rsplit("/", 1)[1]
    client.put(f"/api/admin/hotels/{hotel_id}/subscription", json={"plan": "standard"}, headers=boss)
    guest = client.post(f"{base}/guests", json={"full_name": "Ada Test", "phone": "+2348000000000"}, headers=owner).json()
    start = datetime.now(ZoneInfo("Africa/Lagos")).date()
    booking = client.post(f"{base}/reservations", headers=owner, json={
        "room_id": room, "guest_id": guest["id"], "check_in": str(start), "check_out": str(start + timedelta(1))}).json()
    url = f"{base}/reservations/{booking['id']}"
    payment = client.post(f"{url}/payments", headers=owner,
                          json={"amount_kobo": 1000, "method": "cash", "reference": "C-1"}).json()
    client.post(f"{base}/payments/{payment['id']}/verify", headers=owner)
    for action in ["confirm", "check-in", "check-out"]:
        response = client.post(f"{url}/{action}", headers=owner)
        assert response.status_code == 200, response.text
    assert len(client.get(f"{base}/tasks", headers=owner).json()) == 1
