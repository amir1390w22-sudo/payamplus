
from fastapi import FastAPI, HTTPException, Depends, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field
import sqlite3
import secrets

from server.database import initialize_database, get_connection
from server.auth import (
    hash_password,
    verify_password,
    create_access_token,
    verify_access_token
)
from server.chat import (
    send_message,
    get_messages,
    mark_messages_as_read,
    get_conversations
)
from server.group import (
    create_group,
    add_group_member,
    get_group_members,
    get_my_groups,
    send_group_message,
    get_group_messages,
    promote_group_admin,
    remove_group_member
)
from server.channel import (
    create_channel,
    get_my_channels,
    discover_channels,
    join_channel,
    add_channel_member,
    promote_channel_admin,
    remove_channel_member,
    send_channel_message,
    get_channel_messages,
    get_channel_members
)


app = FastAPI(
    title="PayamPlus",
    description="Private Messages, Groups and Channels",
    version="2.6.0"
)

# Allow the web client hosted on Render to communicate with this API.
# For production, replace ["*"] with the exact web-site origin once confirmed.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

security = HTTPBearer()


@app.on_event("startup")
def startup():
    initialize_database()


# -------------------- Request Models --------------------

class RegisterRequest(BaseModel):
    display_name: str = Field(min_length=2, max_length=50)


class LoginRequest(BaseModel):
    access_code: str = Field(min_length=8, max_length=30)


class MessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=5000)


class GroupCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=50)
    description: str = Field(default="", max_length=500)


class AddGroupMemberRequest(BaseModel):
    user_id: int = Field(gt=0)


class GroupMessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=5000)


class ChannelCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=50)
    description: str = Field(default="", max_length=500)
    is_public: bool = True


class ChannelMessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=5000)


class AddChannelMemberRequest(BaseModel):
    user_id: int = Field(gt=0)


# -------------------- Authentication --------------------

def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security)
):
    user_id = verify_access_token(credentials.credentials)

    if user_id is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired token"
        )

    with get_connection() as connection:
        user = connection.execute(
            """
            SELECT id, username, display_name
            FROM users
            WHERE id = ?
            """,
            (user_id,)
        ).fetchone()

    if user is None:
        raise HTTPException(status_code=401, detail="User not found")

    return dict(user)


# -------------------- General --------------------

@app.get("/")
def home():
    return {
        "name": "PayamPlus",
        "version": "2.6.0",
        "status": "online",
        "database": "SQLite"
    }


@app.get("/health")
def health():
    return {"status": "healthy"}


# -------------------- Registration --------------------

@app.post("/register")
def register(data: RegisterRequest):
    display_name = data.display_name.strip()

    if len(display_name) < 2:
        raise HTTPException(status_code=400, detail="Invalid display name")

    try:
        with get_connection() as connection:
            while True:
                access_code = "AP-" + secrets.token_hex(4).upper()

                existing = connection.execute(
                    "SELECT id FROM users WHERE username = ?",
                    (access_code,)
                ).fetchone()

                if existing is None:
                    break

            code_hash = hash_password(access_code)

            cursor = connection.execute(
                """
                INSERT INTO users
                (username, display_name, password_hash, created_at)
                VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                """,
                (access_code, display_name, code_hash)
            )

            user_id = cursor.lastrowid

        return {
            "success": True,
            "message": "Registration successful. Save your access code!",
            "user": {
                "id": user_id,
                "display_name": display_name,
                "access_code": access_code
            }
        }

    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="Registration conflict")


# -------------------- Login --------------------

@app.post("/login")
def login(data: LoginRequest):
    access_code = data.access_code.strip().upper()

    with get_connection() as connection:
        user = connection.execute(
            """
            SELECT id, username, display_name, password_hash
            FROM users
            WHERE username = ?
            """,
            (access_code,)
        ).fetchone()

    if user is None or not verify_password(access_code, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid access code")

    token = create_access_token(user["id"])

    return {
        "success": True,
        "message": "Login successful",
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user["id"],
            "display_name": user["display_name"]
        }
    }


# -------------------- Profile --------------------

@app.get("/me")
def my_profile(user=Depends(get_current_user)):
    return {"success": True, "user": user}


# -------------------- User Search --------------------

@app.get("/users/search")
def search_users(
    q: str = Query(min_length=2, max_length=50),
    limit: int = Query(default=20, ge=1, le=50),
    current_user=Depends(get_current_user)
):
    search_text = q.strip()

    with get_connection() as connection:
        users = connection.execute(
            """
            SELECT id, username, display_name
            FROM users
            WHERE id != ?
            AND (username LIKE ? OR display_name LIKE ?)
            ORDER BY display_name
            LIMIT ?
            """,
            (
                current_user["id"],
                f"%{search_text}%",
                f"%{search_text}%",
                limit
            )
        ).fetchall()

    return {
        "success": True,
        "count": len(users),
        "users": [
            {
                "id": user["id"],
                "display_name": user["display_name"],
                "access_code": user["username"]
            }
            for user in users
        ]
    }


# -------------------- Private Messages --------------------

@app.post("/messages/{receiver_id}")
def create_private_message(
    receiver_id: int,
    data: MessageRequest,
    current_user=Depends(get_current_user)
):
    try:
        message_id = send_message(
            current_user["id"],
            receiver_id,
            data.content
        )

        return {
            "success": True,
            "message": "Message sent",
            "message_id": message_id
        }

    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@app.get("/messages/{other_user_id}")
def read_private_messages(
    other_user_id: int,
    limit: int = Query(default=50, ge=1, le=100),
    current_user=Depends(get_current_user)
):
    if other_user_id == current_user["id"]:
        raise HTTPException(status_code=400, detail="Invalid user")

    with get_connection() as connection:
        other_user = connection.execute(
            "SELECT id FROM users WHERE id = ?",
            (other_user_id,)
        ).fetchone()

    if other_user is None:
        raise HTTPException(status_code=404, detail="User not found")

    messages = get_messages(current_user["id"], other_user_id, limit)

    return {
        "success": True,
        "count": len(messages),
        "messages": messages
    }


@app.post("/messages/{other_user_id}/read")
def read_message_status(
    other_user_id: int,
    current_user=Depends(get_current_user)
):
    if other_user_id == current_user["id"]:
        raise HTTPException(status_code=400, detail="Invalid user")

    mark_messages_as_read(current_user["id"], other_user_id)

    return {
        "success": True,
        "message": "Messages marked as read"
    }


@app.get("/conversations")
def read_conversations(current_user=Depends(get_current_user)):
    conversations = get_conversations(current_user["id"])

    return {
        "success": True,
        "count": len(conversations),
        "conversations": conversations
    }


# -------------------- Groups --------------------

@app.post("/groups")
def create_new_group(
    data: GroupCreateRequest,
    current_user=Depends(get_current_user)
):
    try:
        group_id = create_group(
            current_user["id"],
            data.name,
            data.description
        )

        return {
            "success": True,
            "message": "Group created successfully",
            "group_id": group_id
        }

    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@app.get("/groups")
def list_my_groups(current_user=Depends(get_current_user)):
    groups = get_my_groups(current_user["id"])

    return {
        "success": True,
        "count": len(groups),
        "groups": groups
    }


@app.post("/groups/{group_id}/members")
def add_member_to_group(
    group_id: int,
    data: AddGroupMemberRequest,
    current_user=Depends(get_current_user)
):
    try:
        add_group_member(group_id, current_user["id"], data.user_id)

        return {
            "success": True,
            "message": "Member added successfully"
        }

    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@app.get("/groups/{group_id}/members")
def list_group_members(
    group_id: int,
    current_user=Depends(get_current_user)
):
    try:
        members = get_group_members(group_id, current_user["id"])

        return {
            "success": True,
            "count": len(members),
            "members": members
        }

    except ValueError as error:
        raise HTTPException(status_code=403, detail=str(error))


@app.post("/groups/{group_id}/admins/{user_id}")
def promote_group_member(
    group_id: int,
    user_id: int,
    current_user=Depends(get_current_user)
):
    try:
        promote_group_admin(
            group_id,
            current_user["id"],
            user_id
        )

        return {
            "success": True,
            "message": "Member promoted to admin"
        }

    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@app.delete("/groups/{group_id}/members/{user_id}")
def delete_group_member(
    group_id: int,
    user_id: int,
    current_user=Depends(get_current_user)
):
    try:
        remove_group_member(
            group_id,
            current_user["id"],
            user_id
        )

        return {
            "success": True,
            "message": "Member removed successfully"
        }

    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@app.post("/groups/{group_id}/messages")
def create_group_message(
    group_id: int,
    data: GroupMessageRequest,
    current_user=Depends(get_current_user)
):
    try:
        message_id = send_group_message(
            group_id,
            current_user["id"],
            data.content
        )

        return {
            "success": True,
            "message": "Group message sent",
            "message_id": message_id
        }

    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@app.get("/groups/{group_id}/messages")
def read_group_messages(
    group_id: int,
    limit: int = Query(default=50, ge=1, le=100),
    current_user=Depends(get_current_user)
):
    try:
        messages = get_group_messages(group_id, current_user["id"], limit)

        return {
            "success": True,
            "count": len(messages),
            "messages": messages
        }

    except ValueError as error:
        raise HTTPException(status_code=403, detail=str(error))


# -------------------- Channels --------------------

@app.post("/channels")
def create_new_channel(
    data: ChannelCreateRequest,
    current_user=Depends(get_current_user)
):
    try:
        channel_id = create_channel(
            current_user["id"],
            data.name,
            data.description,
            data.is_public
        )

        return {
            "success": True,
            "message": "Channel created successfully",
            "channel_id": channel_id
        }

    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@app.get("/channels")
def list_my_channels(current_user=Depends(get_current_user)):
    channels = get_my_channels(current_user["id"])

    return {
        "success": True,
        "count": len(channels),
        "channels": channels
    }


@app.get("/channels/discover")
def search_public_channels(
    q: str = Query(default="", max_length=50),
    current_user=Depends(get_current_user)
):
    channels = discover_channels(current_user["id"], q)

    return {
        "success": True,
        "count": len(channels),
        "channels": channels
    }


@app.post("/channels/{channel_id}/join")
def join_public_channel(
    channel_id: int,
    current_user=Depends(get_current_user)
):
    try:
        joined = join_channel(channel_id, current_user["id"])

        return {
            "success": True,
            "joined": joined,
            "message": (
                "Joined channel successfully"
                if joined else "You are already a member"
            )
        }

    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@app.post("/channels/{channel_id}/members")
def add_member_to_channel(
    channel_id: int,
    data: AddChannelMemberRequest,
    current_user=Depends(get_current_user)
):
    try:
        added = add_channel_member(
            channel_id,
            current_user["id"],
            data.user_id
        )

        return {
            "success": True,
            "added": added,
            "message": (
                "Member added successfully"
                if added else "User is already a member"
            )
        }

    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@app.post("/channels/{channel_id}/admins/{user_id}")
def promote_channel_member(
    channel_id: int,
    user_id: int,
    current_user=Depends(get_current_user)
):
    try:
        promoted = promote_channel_admin(
            channel_id,
            current_user["id"],
            user_id
        )

        return {
            "success": True,
            "promoted": promoted,
            "message": (
                "Member promoted to admin"
                if promoted else "User is already an admin"
            )
        }

    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@app.delete("/channels/{channel_id}/members/{user_id}")
def delete_channel_member(
    channel_id: int,
    user_id: int,
    current_user=Depends(get_current_user)
):
    try:
        remove_channel_member(
            channel_id,
            current_user["id"],
            user_id
        )

        return {
            "success": True,
            "message": "Member removed successfully"
        }

    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@app.get("/channels/{channel_id}/members")
def list_channel_members(
    channel_id: int,
    current_user=Depends(get_current_user)
):
    try:
        members = get_channel_members(channel_id, current_user["id"])

        return {
            "success": True,
            "count": len(members),
            "members": members
        }

    except ValueError as error:
        raise HTTPException(status_code=403, detail=str(error))


@app.post("/channels/{channel_id}/messages")
def publish_channel_message(
    channel_id: int,
    data: ChannelMessageRequest,
    current_user=Depends(get_current_user)
):
    try:
        message_id = send_channel_message(
            channel_id,
            current_user["id"],
            data.content
        )

        return {
            "success": True,
            "message": "Channel message published",
            "message_id": message_id
        }

    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@app.get("/channels/{channel_id}/messages")
def read_channel_messages(
    channel_id: int,
    limit: int = Query(default=50, ge=1, le=100),
    current_user=Depends(get_current_user)
):
    try:
        messages = get_channel_messages(
            channel_id,
            current_user["id"],
            limit
        )

        return {
            "success": True,
            "count": len(messages),
            "messages": messages
        }

    except ValueError as error:
        raise HTTPException(status_code=403, detail=str(error))
