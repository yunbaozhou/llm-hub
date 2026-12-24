import base64
import hashlib
import hmac
import json
from dataclasses import dataclass
from typing import Any

from llm_hub.config import get_settings


class InvalidCursor(ValueError):
    pass


@dataclass(frozen=True)
class Cursor:
    value: str
    entity_id: str


def encode_cursor(value: Any, entity_id: str) -> str:
    payload = json.dumps(
        {"v": value, "id": entity_id}, separators=(",", ":"), default=str
    ).encode()
    signature = hmac.new(
        get_settings().cursor_secret.encode(), payload, hashlib.sha256
    ).digest()[:12]
    return base64.urlsafe_b64encode(signature + payload).decode().rstrip("=")


def decode_cursor(token: str) -> Cursor:
    try:
        padded = token + "=" * (-len(token) % 4)
        signed = base64.urlsafe_b64decode(padded.encode())
        signature, payload = signed[:12], signed[12:]
        expected = hmac.new(
            get_settings().cursor_secret.encode(), payload, hashlib.sha256
        ).digest()[:12]
        if not hmac.compare_digest(signature, expected):
            raise InvalidCursor("Cursor signature is invalid.")
        decoded = json.loads(payload)
        return Cursor(value=str(decoded["v"]), entity_id=str(decoded["id"]))
    except (ValueError, KeyError, json.JSONDecodeError) as exc:
        raise InvalidCursor("Cursor is malformed.") from exc

