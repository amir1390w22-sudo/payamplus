
import os
import re
import json
import hmac
import base64
import hashlib
import secrets
import sqlite3
import asyncio

from pathlib import Path
from datetime import datetime, timezone
from contextlib import contextmanager

from fastapi import (
    FastAPI,
    HTTPException,
    Header,
    WebSocket,
    WebSocketDisconnect
)
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field


# ==================================================
# PAYAMPLUS CONFIGURATION
# ==================================================

APP_NAME = "PayamPlus"
APP_VERSION = "1.0.0"

BASE_DIR = Path(__file__).resolve().parent.parent
DATABASE_DIR = BASE_DIR / "database"
DATABASE_FILE = DATABASE_DIR / "payamplus.db"

DATABASE_DIR.mkdir(parents=True, exist_ok=True)

SECRET_KEY = os.getenv(
    "PAYAMPLUS_SECRET_KEY",
    "CHANGE-THIS-SECRET-BEFORE-PUBLIC-DEPLOYMENT"
).encode("utf-8")

TOKEN_LIFETIME = 60 * 60 * 24  # 24 hours


# ==================================================
# FASTAPI
# ==================================================

app = FastAPI(
    title="PayamPlus API",
    description="Private messaging application API",
    version=APP_VERSION
)

# Development only. Restrict origins before public deployment.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"]
)


# ==================================================
# DATABASE
# ==================================================

@contextmanager
def get_db():
    connection = sqlite3.connect(
        str(DATABASE_FILE),
        timeout=30
    )

    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")

    try:
        yield connection
    finally:
        connection.close()


def initialize_database():
    with get_db() as db:

        db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sender_id INTEGER NOT NULL,
                receiver_id INTEGER NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,

                FOREIGN KEY(sender_id)
                    REFERENCES users(id),

                FOREIGN KEY(receiver_id)
                    REFERENCES users(id)
            )
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_messages_conversation
            ON messages(sender_id, receiver_id, id)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_users_username
            ON users(username)
        """)

        db.commit()


initialize_database()


# ==================================================
# DATE
# ==================================================

def current_time():
    return datetime.now(timezone.utc).isoformat()


# ==================================================
# PASSWORD SECURITY
# ==================================================

def hash_password(password: str) -> str:

    salt = secrets.token_bytes(16)

    password_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        310000
    )

    return (
        base64.urlsafe_b64encode(salt).decode()
        + "."
        + base64.urlsafe_b64encode(password_hash).decode()
    )


def verify_password(password: str, stored_hash: str) -> bool:

    try:
        salt_text, hash_text = stored_hash.split(".")

        salt = base64.urlsafe_b64decode(salt_text)
        original_hash = base64.urlsafe_b64decode(hash_text)

        new_hash = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt,
            310000
        )

        return hmac.compare_digest(
            original_hash,
            new_hash
        )

    except (ValueError, TypeError):
        return False


# ==================================================
# TOKEN SYSTEM
# ==================================================

def encode_part(data: dict) -> str:

    raw = json.dumps(
        data,
        separators=(",", ":")
    ).encode("utf-8")

    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def decode_part(data: str) -> dict:

    padding = "=" * (-len(data) % 4)

    raw = base64.urlsafe_b64decode(
        data + padding
    )

    return json.loads(raw.decode("utf-8"))


def create_token(user_id: int) -> str:

    now = int(datetime.now(timezone.utc).timestamp())

    header = encode_part({
        "alg": "HS256",
        "typ": "JWT"
    })

    payload = encode_part({
        "sub": str(user_id),
        "iat": now,
        "exp": now + TOKEN_LIFETIME
    })

    message = f"{header}.{payload}"

    signature = hmac.new(
        SECRET_KEY,
        message.encode("utf-8"),
        hashlib.sha256
    ).digest()

    signature_text = base64.urlsafe_b64encode(
        signature
    ).rstrip(b"=").decode()

    return f"{message}.{signature_text}"


def verify_token(token: str):

    try:
        header, payload, signature = token.split(".")

        decoded_header = decode_part(header)

        if decoded_header.get("alg") != "HS256":
            return None

        message = f"{header}.{payload}"

        expected = hmac.new(
            SECRET_KEY,
            message.encode("utf-8"),
            hashlib.sha256
        ).digest()

        expected_text = base64.urlsafe_b64encode(
            expected
        ).rstrip(b"=").decode()

        if not hmac.compare_digest(signature, expected_text):
            return None

        data = decode_part(payload)

        now = int(datetime.now(timezone.utc).timestamp())

        if data.get("exp", 0) <= now:
            return None

        return int(data["sub"])

    except (ValueError, TypeError, KeyError):
        return None


def get_current_user(authorization: str = Header(default="")):

    if not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=401,
            detail="Authentication required"
        )

    token = authorization[7:].strip()
    user_id = verify_token(token)

    if not user_id:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired token"
        )

    return user_id


# ==================================================
# REQUEST MODELS
# ==================================================

class RegisterData(BaseModel):

    username: str = Field(
        min_length=3,
        max_length=32
    )

    password: str = Field(
        min_length=8,
        max_length=128
    )


class LoginData(BaseModel):

    username: str = Field(
        min_length=3,
        max_length=32
    )

    password: str = Field(
        min_length=8,
        max_length=128
    )


class MessageData(BaseModel):

    receiver_id: int

    content: str = Field(
        min_length=1,
        max_length=4000
    )


# ==================================================
# ONLINE CONNECTIONS
# ==================================================

connections = {}
connections_lock = asyncio.Lock()


async def add_connection(user_id: int, websocket: WebSocket):

    async with connections_lock:

        connections.setdefault(user_id, set())

        connections[user_id].add(websocket)


async def remove_connection(user_id: int, websocket: WebSocket):

    async with connections_lock:

        if user_id in connections:

            connections[user_id].discard(websocket)

            if not connections[user_id]:
                del connections[user_id]


async def send_to_user(user_id: int, data: dict):

    async with connections_lock:

        sockets = list(connections.get(user_id, set()))

    for socket in sockets:

        try:
            await socket.send_json(data)

        except Exception:
            await remove_connection(user_id, socket)


# ==================================================
# HOME
# ==================================================

@app.get("/")
def home():

    return {
        "name": APP_NAME,
        "version": APP_VERSION,
        "status": "online",
        "database": "SQLite"
    }


@app.get("/health")
def health():

    return {
        "status": "healthy"
    }


# ==================================================
# REGISTER
# ==================================================

@app.post("/register")
def register(data: RegisterData):

    username = data.username.strip().lower()

    if not re.fullmatch(
        r"[a-zA-Z0-9_]+",
        username
    ):

        raise HTTPException(
            status_code=400,
            detail="Username can only contain letters, numbers and underscores"
        )

    if len(data.password) < 8:

        raise HTTPException(
            status_code=400,
            detail="Password must contain at least 8 characters"
        )

    with get_db() as db:

        existing = db.execute(
            "SELECT id FROM users WHERE username = ?",
            (username,)
        ).fetchone()

        if existing:

            raise HTTPException(
                status_code=409,
                detail="Username already exists"
            )

        try:

            cursor = db.execute(
                """
                INSERT INTO users
                (username, password_hash, created_at)
                VALUES (?, ?, ?)
                """,
                (
                    username,
                    hash_password(data.password),
                    current_time()
                )
            )

            db.commit()

            user_id = cursor.lastrowid

        except sqlite3.IntegrityError:

            raise HTTPException(
                status_code=409,
                detail="Username already exists"
            )

    return {
        "success": True,
        "message": "Registration successful",
        "user": {
            "id": user_id,
            "username": username
        }
    }


# ==================================================
# LOGIN
# ==================================================

@app.post("/login")
def login(data: LoginData):

    username = data.username.strip().lower()

    with get_db() as db:

        user = db.execute(
            """
            SELECT id, username, password_hash
            FROM users
            WHERE username = ?
            """,
            (username,)
        ).fetchone()

        if not user or not verify_password(
            data.password,
            user["password_hash"]
        ):

            raise HTTPException(
                status_code=401,
                detail="Incorrect username or password"
            )

        token = create_token(user["id"])

    return {
        "success": True,
        "message": "Login successful",
        "token": token,
        "user": {
            "id": user["id"],
            "username": user["username"]
        }
    }


# ==================================================
# MY PROFILE
# ==================================================

@app.get("/me")
def my_profile(user_id: int = __import__("fastapi").Depends(get_current_user)):

    with get_db() as db:

        user = db.execute(
            """
            SELECT id, username, created_at
            FROM users
            WHERE id = ?
            """,
            (user_id,)
        ).fetchone()

        if not user:

            raise HTTPException(
                status_code=404,
                detail="User not found"
            )

    return dict(user)


# ==================================================
# SEARCH USERS
# ==================================================

@app.get("/users")
def search_users(
    q: str,
    user_id: int = __import__("fastapi").Depends(get_current_user)
):

    q = q.strip().lower()

    if len(q) < 1:

        return []

    with get_db() as db:

        users = db.execute(
            """
            SELECT id, username
            FROM users
            WHERE username LIKE ? AND id != ?
            ORDER BY username
            LIMIT 30
            """,
            (f"%{q}%", user_id)
        ).fetchall()

    return [
        dict(user)
        for user in users
    ]


# ==================================================
# MESSAGE HISTORY
# ==================================================

@app.get("/messages/{other_user_id}")
def get_messages(
    other_user_id: int,
    user_id: int = __import__("fastapi").Depends(get_current_user)
):

    if other_user_id == user_id:

        raise HTTPException(
            status_code=400,
            detail="You cannot chat with yourself"
        )

    with get_db() as db:

        other_user = db.execute(
            "SELECT id FROM users WHERE id = ?",
            (other_user_id,)
        ).fetchone()

        if not other_user:

            raise HTTPException(
                status_code=404,
                detail="User not found"
            )

        messages = db.execute(
            """
            SELECT id, sender_id, receiver_id, content, created_at
            FROM messages

            WHERE
                (sender_id = ? AND receiver_id = ?)
                OR
                (sender_id = ? AND receiver_id = ?)

            ORDER BY id DESC
            LIMIT 100
            """,
            (
                user_id,
                other_user_id,
                other_user_id,
                user_id
            )
        ).fetchall()

    return [
        dict(message)
        for message in reversed(messages)
    ]


# ==================================================
# SEND MESSAGE THROUGH HTTP
# ==================================================

@app.post("/messages")
async def send_message(
    data: MessageData,
    user_id: int = __import__("fastapi").Depends(get_current_user)
):

    content = data.content.strip()

    if not content:

        raise HTTPException(
            status_code=400,
            detail="Message cannot be empty"
        )

    if data.receiver_id == user_id:

        raise HTTPException(
            status_code=400,
            detail="You cannot message yourself"
        )

    with get_db() as db:

        receiver = db.execute(
            "SELECT id FROM users WHERE id = ?",
            (data.receiver_id,)
        ).fetchone()

        if not receiver:

            raise HTTPException(
                status_code=404,
                detail="Receiver not found"
            )

        cursor = db.execute(
            """
            INSERT INTO messages
            (sender_id, receiver_id, content, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (
                user_id,
                data.receiver_id,
                content,
                current_time()
            )
        )

        db.commit()

        message = db.execute(
            """
            SELECT id, sender_id, receiver_id, content, created_at
            FROM messages
            WHERE id = ?
            """,
            (cursor.lastrowid,)
        ).fetchone()

        response = dict(message)

    await send_to_user(data.receiver_id, {
        "type": "message",
        **response
    })

    await send_to_user(user_id, {
        "type": "message",
        **response
    })

    return {
        "success": True,
        "message": response
    }


# ==================================================
# PRIVATE WEBSOCKET CHAT
# ==================================================

@app.websocket("/ws/{other_user_id}")
async def private_chat(
    websocket: WebSocket,
    other_user_id: int,
    token: str
):

    user_id = verify_token(token)

    if not user_id or user_id == other_user_id:

        await websocket.close(code=1008)
        return

    with get_db() as db:

        users = db.execute(
            """
            SELECT id FROM users
            WHERE id IN (?, ?)
            """,
            (user_id, other_user_id)
        ).fetchall()

        if len(users) != 2:

            await websocket.close(code=1008)
            return

    await websocket.accept()

    await add_connection(user_id, websocket)

    await websocket.send_json({
        "type": "connected",
        "user_id": user_id,
        "other_user_id": other_user_id
    })

    try:

        while True:

            raw = await websocket.receive_text()

            if len(raw) > 10000:
                continue

            try:

                data = json.loads(raw)

                content = data.get("content", "")

                if not isinstance(content, str):
                    continue

                content = content.strip()

                if not content or len(content) > 4000:
                    continue

            except (json.JSONDecodeError, AttributeError):
                continue

            with get_db() as db:

                cursor = db.execute(
                    """
                    INSERT INTO messages
                    (sender_id, receiver_id, content, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        user_id,
                        other_user_id,
                        content,
                        current_time()
                    )
                )

                db.commit()

                message = db.execute(
                    """
                    SELECT id, sender_id, receiver_id, content, created_at
                    FROM messages
                    WHERE id = ?
                    """,
                    (cursor.lastrowid,)
                ).fetchone()

                response = dict(message)

            await send_to_user(user_id, {
                "type": "message",
                **response
            })

            await send_to_user(other_user_id, {
                "type": "message",
                **response
            })

    except WebSocketDisconnect:
        pass

    finally:

        await remove_connection(user_id, websocket)


# ==================================================
# ONLINE STATUS
# ==================================================

@app.get("/online")
async def online_users(
    user_id: int = __import__("fastapi").Depends(get_current_user)
):

    async with connections_lock:

        online_ids = list(connections.keys())

    return {
        "online_users": [
            item for item in online_ids
            if connections.get(item)
        ]
    }


# ==================================================
# STARTUP MESSAGE
# ==================================================

@app.on_event("startup")
async def startup_event():

    print("=" * 45)
    print("PAYAMPLUS SERVER STARTED")
    print("Version:", APP_VERSION)
    print("Database:", DATABASE_FILE)
    print("API: http://127.0.0.1:8000")
    print("Docs: http://127.0.0.1:8000/docs")
    print("=" * 45)
