# Every test runs in a transaction that is rolled back, so no test data is saved.
import uuid
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.deps import get_db
from app.core.tenant import tenant
from app.database import engine
from app.main import app
from app.models.tenancy import Department


@pytest.fixture
def env():
    connection = engine.connect()
    transaction = connection.begin()

    def session():
        return Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False)

    def override():
        with session() as db:
            yield db

    app.dependency_overrides[get_db] = override
    yield TestClient(app), session
    app.dependency_overrides.clear()
    transaction.rollback()
    connection.close()


def account(client):
    email = f"{uuid.uuid4().hex}@example.com"
    body = {"email": email, "password": "a-long-test-password", "full_name": "Test User"}
    assert client.post("/api/auth/register", json=body).status_code == 201
    token = client.post("/api/auth/login", json=body).json()["access_token"]
    return email, {"Authorization": f"Bearer {token}"}


def hotel(client, headers):
    return client.post("/api/hotels", json={"name": "Test Hotel"}, headers=headers).json()["id"]


def test_wrong_password_and_logout(env):
    client, _ = env
    email, headers = account(client)
    assert client.post("/api/auth/login", json={"email": email, "password": "wrong"}).status_code == 401
    assert client.post("/api/auth/logout", headers=headers).status_code == 204
    assert client.get("/api/auth/me", headers=headers).status_code == 401


def test_hotels_are_isolated(env):
    client, session = env
    _, a = account(client)
    _, b = account(client)
    hotel_a, hotel_b = hotel(client, a), hotel(client, b)
    url = f"/api/hotels/{hotel_a}/departments"
    assert client.post(url, json={"name": "Kitchen"}, headers=a).status_code == 201
    assert client.get(url, headers=b).status_code == 404
    assert client.get(f"/api/hotels/{hotel_b}/departments", headers=b).json() == []
    with session() as db, tenant(db, hotel_b):  # the database blocks it even without a filter
        assert db.scalars(select(Department)).all() == []


def test_receptionist_cannot_rename_hotel(env):
    client, _ = env
    _, owner = account(client)
    email, staff = account(client)
    hotel_id = hotel(client, owner)
    body = {"email": email, "role": "receptionist"}
    assert client.post(f"/api/hotels/{hotel_id}/staff", json=body, headers=owner).status_code == 201
    assert client.patch(f"/api/hotels/{hotel_id}", json={"name": "Changed"}, headers=staff).status_code == 403
