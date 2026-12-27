
from server.database import get_connection


def create_channel(creator_id, name, description="", is_public=True):
    name = name.strip()
    description = description.strip()

    if len(name) < 2:
        raise ValueError("Channel name must contain at least 2 characters")

    with get_connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO channels
            (name, description, creator_id, is_public)
            VALUES (?, ?, ?, ?)
            """,
            (name, description, creator_id, int(is_public))
        )

        channel_id = cursor.lastrowid

        connection.execute(
            """
            INSERT INTO channel_members
            (channel_id, user_id, role)
            VALUES (?, ?, 'owner')
            """,
            (channel_id, creator_id)
        )

        return channel_id


def get_my_channels(user_id):
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT
                c.id, c.name, c.description, c.creator_id,
                c.is_public, c.created_at, cm.role,
                (
                    SELECT COUNT(*)
                    FROM channel_members
                    WHERE channel_id = c.id
                ) AS member_count
            FROM channels c
            INNER JOIN channel_members cm ON cm.channel_id = c.id
            WHERE cm.user_id = ?
            ORDER BY c.id DESC
            """,
            (user_id,)
        ).fetchall()

        return [dict(row) for row in rows]


def discover_channels(user_id, search=""):
    search = search.strip()

    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT
                c.id, c.name, c.description,
                c.creator_id, c.created_at,
                (
                    SELECT COUNT(*)
                    FROM channel_members
                    WHERE channel_id = c.id
                ) AS member_count
            FROM channels c
            WHERE c.is_public = 1
            AND c.id NOT IN (
                SELECT channel_id
                FROM channel_members
                WHERE user_id = ?
            )
            AND (c.name LIKE ? OR c.description LIKE ?)
            ORDER BY c.id DESC
            LIMIT 50
            """,
            (user_id, f"%{search}%", f"%{search}%")
        ).fetchall()

        return [dict(row) for row in rows]


def join_channel(channel_id, user_id):
    with get_connection() as connection:
        channel = connection.execute(
            "SELECT id, is_public FROM channels WHERE id = ?",
            (channel_id,)
        ).fetchone()

        if channel is None:
            raise ValueError("Channel not found")

        if not channel["is_public"]:
            raise ValueError("This channel is private")

        existing = connection.execute(
            """
            SELECT id FROM channel_members
            WHERE channel_id = ? AND user_id = ?
            """,
            (channel_id, user_id)
        ).fetchone()

        if existing:
            return False

        connection.execute(
            """
            INSERT INTO channel_members
            (channel_id, user_id, role)
            VALUES (?, ?, 'member')
            """,
            (channel_id, user_id)
        )

        return True


def add_channel_member(channel_id, requester_id, user_id):
    with get_connection() as connection:
        channel = connection.execute(
            "SELECT id FROM channels WHERE id = ?",
            (channel_id,)
        ).fetchone()

        if channel is None:
            raise ValueError("Channel not found")

        requester = connection.execute(
            """
            SELECT role FROM channel_members
            WHERE channel_id = ? AND user_id = ?
            """,
            (channel_id, requester_id)
        ).fetchone()

        if requester is None or requester["role"] not in ("owner", "admin"):
            raise ValueError("Only channel admins can add members")

        target = connection.execute(
            "SELECT id FROM users WHERE id = ?",
            (user_id,)
        ).fetchone()

        if target is None:
            raise ValueError("User not found")

        existing = connection.execute(
            """
            SELECT id FROM channel_members
            WHERE channel_id = ? AND user_id = ?
            """,
            (channel_id, user_id)
        ).fetchone()

        if existing:
            return False

        connection.execute(
            """
            INSERT INTO channel_members
            (channel_id, user_id, role)
            VALUES (?, ?, 'member')
            """,
            (channel_id, user_id)
        )

        return True


def promote_channel_admin(channel_id, owner_id, user_id):
    with get_connection() as connection:
        owner = connection.execute(
            """
            SELECT role FROM channel_members
            WHERE channel_id = ? AND user_id = ?
            """,
            (channel_id, owner_id)
        ).fetchone()

        if owner is None or owner["role"] != "owner":
            raise ValueError("Only the channel owner can promote admins")

        member = connection.execute(
            """
            SELECT role FROM channel_members
            WHERE channel_id = ? AND user_id = ?
            """,
            (channel_id, user_id)
        ).fetchone()

        if member is None:
            raise ValueError("User is not a channel member")

        if member["role"] == "owner":
            raise ValueError("Owner role cannot be changed")

        if member["role"] == "admin":
            return False

        connection.execute(
            """
            UPDATE channel_members
            SET role = 'admin'
            WHERE channel_id = ? AND user_id = ?
            """,
            (channel_id, user_id)
        )

        return True


def remove_channel_member(channel_id, requester_id, user_id):
    with get_connection() as connection:
        requester = connection.execute(
            """
            SELECT role FROM channel_members
            WHERE channel_id = ? AND user_id = ?
            """,
            (channel_id, requester_id)
        ).fetchone()

        if requester is None or requester["role"] not in ("owner", "admin"):
            raise ValueError("Only channel admins can remove members")

        target = connection.execute(
            """
            SELECT role FROM channel_members
            WHERE channel_id = ? AND user_id = ?
            """,
            (channel_id, user_id)
        ).fetchone()

        if target is None:
            raise ValueError("User is not a channel member")

        if target["role"] == "owner":
            raise ValueError("The channel owner cannot be removed")

        if requester["role"] == "admin" and target["role"] == "admin":
            raise ValueError("An admin cannot remove another admin")

        connection.execute(
            """
            DELETE FROM channel_members
            WHERE channel_id = ? AND user_id = ?
            """,
            (channel_id, user_id)
        )

        return True


def send_channel_message(channel_id, sender_id, content):
    content = content.strip()

    if not content:
        raise ValueError("Message cannot be empty")

    if len(content) > 5000:
        raise ValueError("Message is too long")

    with get_connection() as connection:
        channel = connection.execute(
            "SELECT id FROM channels WHERE id = ?",
            (channel_id,)
        ).fetchone()

        if channel is None:
            raise ValueError("Channel not found")

        member = connection.execute(
            """
            SELECT role FROM channel_members
            WHERE channel_id = ? AND user_id = ?
            """,
            (channel_id, sender_id)
        ).fetchone()

        if member is None:
            raise ValueError("You are not a channel member")

        if member["role"] not in ("owner", "admin"):
            raise ValueError("Only channel admins can publish messages")

        cursor = connection.execute(
            """
            INSERT INTO channel_messages
            (channel_id, sender_id, content, message_type)
            VALUES (?, ?, ?, 'text')
            """,
            (channel_id, sender_id, content)
        )

        return cursor.lastrowid


def get_channel_messages(channel_id, user_id, limit=50):
    limit = max(1, min(int(limit), 100))

    with get_connection() as connection:
        member = connection.execute(
            """
            SELECT id FROM channel_members
            WHERE channel_id = ? AND user_id = ?
            """,
            (channel_id, user_id)
        ).fetchone()

        if member is None:
            raise ValueError("You are not a channel member")

        rows = connection.execute(
            """
            SELECT
                m.id, m.channel_id, m.sender_id,
                u.display_name AS sender_name,
                m.content, m.message_type, m.created_at
            FROM channel_messages m
            INNER JOIN users u ON u.id = m.sender_id
            WHERE m.channel_id = ?
            ORDER BY m.id DESC
            LIMIT ?
            """,
            (channel_id, limit)
        ).fetchall()

        return [dict(row) for row in reversed(rows)]


def get_channel_members(channel_id, user_id):
    with get_connection() as connection:
        member = connection.execute(
            """
            SELECT id FROM channel_members
            WHERE channel_id = ? AND user_id = ?
            """,
            (channel_id, user_id)
        ).fetchone()

        if member is None:
            raise ValueError("You are not a channel member")

        rows = connection.execute(
            """
            SELECT
                u.id, u.display_name, u.profile_image,
                cm.role, cm.joined_at
            FROM channel_members cm
            INNER JOIN users u ON u.id = cm.user_id
            WHERE cm.channel_id = ?
            ORDER BY
                CASE cm.role
                    WHEN 'owner' THEN 1
                    WHEN 'admin' THEN 2
                    ELSE 3
                END,
                cm.joined_at
            """,
            (channel_id,)
        ).fetchall()

        return [dict(row) for row in rows]
