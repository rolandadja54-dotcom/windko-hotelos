"""Meta WhatsApp Cloud API. Another provider only needs these two functions."""
import hashlib
import hmac
import logging
import os
import httpx


def valid_signature(body: bytes, header: str) -> bool:
    secret = os.getenv("WHATSAPP_APP_SECRET", "")
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return bool(secret) and hmac.compare_digest(expected.encode(), header.encode())


def send(phone_number_id: str, to: str, text: str):
    token, version = os.getenv("WHATSAPP_ACCESS_TOKEN"), os.getenv("WHATSAPP_API_VERSION")
    if not token or not version:
        logging.warning("WhatsApp is not configured, so the reply was not sent")
        return
    try:
        httpx.post(f"https://graph.facebook.com/{version}/{phone_number_id}/messages", timeout=15,
                   headers={"Authorization": f"Bearer {token}"},
                   json={"messaging_product": "whatsapp", "to": to, "type": "text", "text": {"body": text}}
                   ).raise_for_status()
    except httpx.HTTPError as error:
        logging.error("WhatsApp send failed: %s", error)
