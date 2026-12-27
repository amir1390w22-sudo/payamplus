
import os
import json
import hmac
import hashlib
import secrets
import base64
import time

SECRET_KEY = os.getenv(
    "PAYAMPLUS_SECRET_KEY",
    "CHANGE_THIS_SECRET_BEFORE_PUBLIC_RELEASE"
)

TOKEN_EXPIRE_SECONDS = 60 * 60 * 24


def encode_data(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def decode_data(data):
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def hash_password(password):
    salt = secrets.token_bytes(16)

    password_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        310000
    )

    return encode_data(salt) + "$" + encode_data(password_hash)


def verify_password(password, stored_hash):
    try:
        salt_text, hash_text = stored_hash.split("$", 1)
        salt = decode_data(salt_text)
        expected_hash = decode_data(hash_text)

        actual_hash = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt,
            310000
        )

        return hmac.compare_digest(actual_hash, expected_hash)

    except Exception:
        return False


def create_access_token(user_id):
    payload = {
        "user_id": user_id,
        "expires_at": int(time.time()) + TOKEN_EXPIRE_SECONDS
    }

    payload_bytes = json.dumps(
        payload,
        separators=(",", ":")
    ).encode("utf-8")

    encoded_payload = encode_data(payload_bytes)

    signature = hmac.new(
        SECRET_KEY.encode("utf-8"),
        encoded_payload.encode("utf-8"),
        hashlib.sha256
    ).digest()

    return encoded_payload + "." + encode_data(signature)


def verify_access_token(token):
    try:
        encoded_payload, encoded_signature = token.split(".", 1)

        expected_signature = hmac.new(
            SECRET_KEY.encode("utf-8"),
            encoded_payload.encode("utf-8"),
            hashlib.sha256
        ).digest()

        received_signature = decode_data(encoded_signature)

        if not hmac.compare_digest(
            expected_signature,
            received_signature
        ):
            return None

        payload = json.loads(
            decode_data(encoded_payload).decode("utf-8")
        )

        if int(payload["expires_at"]) < int(time.time()):
            return None

        return int(payload["user_id"])

    except Exception:
        return None
