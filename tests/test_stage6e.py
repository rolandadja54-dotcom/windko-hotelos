from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from test_stage3 import account, env
from test_stage4 import admin
from test_stage6a import setup


def test_signup_approval_and_complaint_history(env):
    client, session = env
    boss = admin(client, session)
    _, owner = account(client)
    _, worker = account(client)
    base, room = setup(client, owner)
    client.put(f"/api/admin/hotels/{base.rsplit('/', 1)[1]}/subscription", json={"plan": "standard"}, headers=boss)

    def post(path, body=None, headers=owner):
        response = client.post(path, json=body, headers=headers)
        assert response.status_code < 300, response.text
        return response.json()

    guest = post(f"{base}/guests", {"full_name": "Ada Test", "phone": "+2348000000000"})
    start = datetime.now(ZoneInfo("Africa/Lagos")).date()
    booking = post(f"{base}/reservations", {"room_id": room, "guest_id": guest["id"],
                   "check_in": str(start), "check_out": str(start + timedelta(1))})
    url = f"{base}/reservations/{booking['id']}"
    payment = post(f"{url}/payments", {"amount_kobo": 1000, "method": "cash", "reference": "E-1"})
    for path in [f"{base}/payments/{payment['id']}/verify", f"{url}/confirm", f"{url}/check-in"]:
        post(path)

    code = client.get(f"{base}/join-requests", headers=owner).json()["code"]
    post("/api/join", {"code": code, "phone": "+2348111111111", "role": "maintenance"}, worker)
    assert client.get(f"{base}/board", headers=worker).status_code == 404  # not approved yet
    request = client.get(f"{base}/join-requests", headers=owner).json()["requests"][0]
    post(f"{base}/join-requests/{request['id']}/approve")

    post(f"{base}/complaints", {"category": "room", "description": "Socket is sparking", "room_id": room})
    item = client.get(f"{base}/board", headers=worker).json()[0]
    assert (item["room"], item["occupant"]) == ("1", "Ada Test")
    post(f"{base}/complaints/{item['id']}/resolve", {"resolution": "Replaced"}, worker)
    done = client.get(f"{base}/board", headers=worker).json()[0]
    assert done["status"] == "resolved" and done["resolved_at"] and done["done_by"]
    assert client.get(f"{base}/overview", headers=owner).json()["done"] == 1
