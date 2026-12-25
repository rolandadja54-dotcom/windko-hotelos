import hashlib
import hmac
import json
from datetime import date, timedelta
from app.integrations import whatsapp
from test_stage3 import account, env, hotel
from test_stage4 import admin
from test_stage6a import setup


def test_chat_creates_enquiry_and_hands_over(env):
    client, _ = env
    _, owner = account(client)
    base, _room = setup(client, owner)

    def say(text):
        body = {"phone": "+2348000000001", "message": text}
        return client.post(f"{base}/whatsapp/simulate", json=body, headers=owner).json()["reply"]

    start = date.today() + timedelta(10)
    say("book")
    say(start.strftime("%d/%m/%Y"))
    assert "Available rooms" in say((start + timedelta(2)).strftime("%d/%m/%Y"))
    say("1")
    assert "not confirmed yet" in say("Ada Test")
    booking = client.get(f"{base}/reservations", headers=owner).json()[0]
    assert booking["status"] == "enquiry"
    assert client.post(f"{base}/reservations/{booking['id']}/approve", headers=owner).json()["status"] == "pending"
    assert "team" in say("I want to speak to staff")
    assert say("hello") is None


def test_webhook_checks_signature_and_ignores_duplicates(env, monkeypatch):
    client, session = env
    sent = []
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "test-secret")
    monkeypatch.setattr(whatsapp, "send", lambda *args: sent.append(args))
    boss = admin(client, session)
    _, owner = account(client)
    hotel_id = hotel(client, owner)
    number = "999000111222"
    client.put(f"/api/admin/hotels/{hotel_id}/whatsapp-channel", json={"phone_number_id": number}, headers=boss)
    body = json.dumps({"entry": [{"changes": [{"value": {"metadata": {"phone_number_id": number}, "messages": [
        {"id": "wamid.test-1", "from": "2348000000002", "type": "text", "text": {"body": "hello"}}]}}]}]}).encode()
    good = "sha256=" + hmac.new(b"test-secret", body, hashlib.sha256).hexdigest()
    assert client.post("/webhooks/whatsapp", content=body, headers={"x-hub-signature-256": "wrong"}).status_code == 403
    for _ in range(2):
        assert client.post("/webhooks/whatsapp", content=body, headers={"x-hub-signature-256": good}).status_code == 200
    assert len(sent) == 1
