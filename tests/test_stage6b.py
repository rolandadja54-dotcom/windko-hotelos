from datetime import date, timedelta
from test_stage3 import account, env, hotel
from test_stage6a import setup


def test_complaint_needs_resolution_note(env):
    client, _ = env
    _, owner = account(client)
    base = f"/api/hotels/{hotel(client, owner)}"
    body = {"category": "noise", "description": "Loud music next door"}
    item = client.post(f"{base}/complaints", json=body, headers=owner).json()
    url = f"{base}/complaints/{item['id']}"
    assert client.patch(url, json={"status": "resolved"}, headers=owner).status_code == 422
    done = client.patch(url, json={"status": "resolved", "resolution": "Spoke to them"}, headers=owner)
    assert done.json()["status"] == "resolved"
    _, stranger = account(client)
    assert client.get(f"{base}/complaints", headers=stranger).status_code == 404


def test_daily_report_counts_only_verified_money(env):
    client, _ = env
    _, owner = account(client)
    base, room = setup(client, owner)
    guest = client.post(f"{base}/guests", json={"full_name": "Ada Test", "phone": "+2348000000000"}, headers=owner).json()
    today = client.get(f"{base}/reports/daily", headers=owner).json()["date"]
    booking = client.post(f"{base}/reservations", headers=owner, json={
        "room_id": room, "guest_id": guest["id"], "check_in": today, "check_out": str(date.fromisoformat(today) + timedelta(1))}).json()
    url = f"{base}/reservations/{booking['id']}/payments"
    payment = client.post(url, headers=owner, json={"amount_kobo": 1000, "method": "cash", "reference": "R-1"}).json()

    def revenue():
        return client.get(f"{base}/reports/daily", headers=owner).json()["verified_revenue_kobo"]

    assert revenue() == 0
    client.post(f"{base}/payments/{payment['id']}/verify", headers=owner)
    assert revenue() == 1000
