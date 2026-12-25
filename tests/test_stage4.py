from sqlalchemy import update
from app.models.access import User
from test_stage3 import account, env, hotel


def admin(client, session):
    email, headers = account(client)
    with session() as db:
        db.execute(update(User).where(User.email == email).values(is_super_admin=True))
        db.commit()
    return headers


def test_only_premium_gets_a_second_property(env):
    client, session = env
    boss = admin(client, session)
    _, owner = account(client)
    hotel_id = hotel(client, owner)
    url = f"/api/admin/hotels/{hotel_id}/subscription"
    second = {"name": "Second Hotel"}
    assert client.put(url, json={"plan": "premium"}, headers=owner).status_code == 403
    for plan in ["basic", "standard"]:
        assert client.put(url, json={"plan": plan}, headers=boss).status_code == 200
        assert client.post("/api/hotels", json=second, headers=owner).status_code == 403
    client.put(url, json={"plan": "premium"}, headers=boss)
    assert client.post("/api/hotels", json=second, headers=owner).status_code == 201
    client.put(url, json={"plan": "premium", "status": "cancelled"}, headers=boss)
    shown = client.get(f"/api/hotels/{hotel_id}/subscription", headers=owner).json()
    assert shown["features"] == [] and shown["active"] is False


def test_basic_staff_limit(env):
    client, _ = env
    _, owner = account(client)
    url = f"/api/hotels/{hotel(client, owner)}/staff"
    codes = []
    for _ in range(5):
        email, _headers = account(client)
        codes.append(client.post(url, json={"email": email, "role": "receptionist"}, headers=owner).status_code)
    assert codes == [201, 201, 201, 201, 403]
