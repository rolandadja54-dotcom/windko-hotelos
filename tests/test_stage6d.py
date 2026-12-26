from test_stage3 import account, env, hotel
from test_stage4 import admin


def test_whatsapp_complaint_reaches_maintenance(env):
    client, session = env
    boss = admin(client, session)
    _, owner = account(client)
    email, worker = account(client)
    hotel_id = hotel(client, owner)
    base = f"/api/hotels/{hotel_id}"
    client.put(f"/api/admin/hotels/{hotel_id}/subscription", json={"plan": "standard"}, headers=boss)
    assert client.post(f"{base}/staff", json={"email": email, "role": "maintenance"}, headers=owner).status_code == 201
    client.post(f"{base}/whatsapp/simulate", json={"phone": "+2348000000009", "message": "My AC is not working"}, headers=owner)
    assert client.get(f"{base}/me", headers=worker).json()["role"] == "maintenance"
    assert client.get(f"{base}/payments", headers=worker).status_code == 403
    assert client.get(f"{base}/payments", headers=owner).json() == []
    mine = client.get(f"{base}/complaints/mine", headers=worker).json()
    assert len(mine) == 1 and mine[0]["category"] == "room"
    done = client.post(f"{base}/complaints/{mine[0]['id']}/resolve", json={"resolution": "Fixed"}, headers=worker)
    assert done.json()["status"] == "resolved"
