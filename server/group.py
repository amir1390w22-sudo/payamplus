
from server.database import get_connection


def create_group(creator_id: int, name: str, description: str = ""):
    name = name.strip()
    description = description.strip()

    if len(name) < 2:
        raise ValueError("Group name must contain at least 2 characters")

    if len(name) > 50:
        raise ValueError("Group name is too long")

    with get_connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO groups (name, description, creator_id)
            VALUES (?, ?, ?)
            """,
            (name, description, creator_id)
        )

        group_id = cursor.lastrowid

        connection.execute(
            """
            INSERT INTO group_members (group_id, user_id, role)
            VALUES (?, ?, 'admin')
            """,
            (group_id, creator_id)
        )

        return group_id


def add_group_member(group_id: int, admin_id: int, user_id: int):
    with get_connection() as connection:
        group = connection.execute(
            "SELECT id FROM groups WHERE id = ?",
            (group_id,)
        ).fetchone()

        if group is None:
            raise ValueError("Group not found")

        admin = connection.execute(
            """
            SELECT role FROM group_members
            WHERE group_id = ? AND user_id = ?
            """,
            (group_id, admin_id)
        ).fetchone()

        if admin is None or admin["role"] != "admin":
            raise ValueError("Only group admins can add members")

        user = connection.execute(
            "SELECT id FROM users WHERE id = ?",
            (user_id,)
        ).fetchone()

        if user is None:
            raise ValueError("User not found")

        existing = connection.execute(
            """
            SELECT id FROM group_members
            WHERE group_id = ? AND user_id = ?
            """,
            (group_id, user_id)
        ).fetchone()

        if existing:
            raise ValueError("User is already a member")

        connection.execute(
            """
            INSERT INTO group_members (group_id, user_id)
            VALUES (?, ?)
            """,
            (group_id, user_id)
        )

        return True


def promote_group_admin(group_id: int, requester_id: int, user_id: int):
    with get_connection() as connection:
        group = connection.execute(
            """
            SELECT creator_id FROM groups
            WHERE id = ?
            """,
            (group_id,)
        ).fetchone()

        if group is None:
            raise ValueError("Group not found")

        if group["creator_id"] != requester_id:
            raise ValueError("Only the group creator can promote admins")

        member = connection.execute(
            """
            SELECT id, role FROM group_members
            WHERE group_id = ? AND user_id = ?
            """,
            (group_id, user_id)
        ).fetchone()

        if member is None:
            raise ValueError("User is not a member of this group")

        if member["role"] == "admin":
            raise ValueError("User is already an admin")

        connection.execute(
            """
            UPDATE group_members
            SET role = 'admin'
            WHERE group_id = ? AND user_id = ?
            """,
            (group_id, user_id)
        )

        return True


def remove_group_member(group_id: int, requester_id: int, user_id: int):
    with get_connection() as connection:
        group = connection.execute(
            """
            SELECT creator_id FROM groups
            WHERE id = ?
            """,
            (group_id,)
        ).fetchone()

        if group is None:
            raise ValueError("Group not found")

        requester = connection.execute(
            """
            SELECT role FROM group_members
            WHERE group_id = ? AND user_id = ?
            """,
            (group_id, requester_id)
        ).fetchone()

        if requester is None or requester["role"] != "admin":
            raise ValueError("Only group admins can remove members")

        target = connection.execute(
            """
            SELECT role FROM group_members
            WHERE group_id = ? AND user_id = ?
            """,
            (group_id, user_id)
        ).fetchone()

        if target is None:
            raise ValueError("User is not a member of this group")

        if user_id == group["creator_id"]:
            raise ValueError("The group creator cannot be removed")

        if target["role"] == "admin" and requester_id != group["creator_id"]:
            raise ValueError("Only the group creator can remove another admin")

        connection.execute(
            """
            DELETE FROM group_members
            WHERE group_id = ? AND user_id = ?
            """,
            (group_id, user_id)
        )

        return True


def get_group_members(group_id: int, user_id: int):
    with get_connection() as connection:
        membership = connection.execute(
            """
            SELECT id FROM group_members
            WHERE group_id = ? AND user_id = ?
            """,
            (group_id, user_id)
        ).fetchone()

        if membership is None:
            raise ValueError("You are not a member of this group")

        members = connection.execute(
            """
            SELECT
                u.id,
                u.display_name,
                gm.role,
                gm.joined_at
            FROM group_members gm
            JOIN users u ON u.id = gm.user_id
            WHERE gm.group_id = ?
            ORDER BY
                CASE WHEN gm.role = 'admin' THEN 0 ELSE 1 END,
                gm.joined_at
            """,
            (group_id,)
        ).fetchall()

        return [dict(member) for member in members]


def get_my_groups(user_id: int):
    with get_connection() as connection:
        groups = connection.execute(
            """
            SELECT
                g.id,
                g.name,
                g.description,
                g.creator_id,
                g.created_at,
                gm.role,
                (
                    SELECT COUNT(*)
                    FROM group_members members
                    WHERE members.group_id = g.id
                ) AS member_count
            FROM group_members gm
            JOIN groups g ON g.id = gm.group_id
            WHERE gm.user_id = ?
            ORDER BY g.id DESC
            """,
            (user_id,)
        ).fetchall()

        return [dict(group) for group in groups]


def send_group_message(group_id: int, sender_id: int, content: str):
    content = content.strip()

    if not content:
        raise ValueError("Message cannot be empty")

    with get_connection() as connection:
        membership = connection.execute(
            """
            SELECT id FROM group_members
            WHERE group_id = ? AND user_id = ?
            """,
            (group_id, sender_id)
        ).fetchone()

        if membership is None:
            raise ValueError("You are not a member of this group")

        cursor = connection.execute(
            """
            INSERT INTO group_messages
            (group_id, sender_id, content)
            VALUES (?, ?, ?)
            """,
            (group_id, sender_id, content)
        )

        return cursor.lastrowid


def get_group_messages(group_id: int, user_id: int, limit: int = 50):
    limit = max(1, min(limit, 100))

    with get_connection() as connection:
        membership = connection.execute(
            """
            SELECT id FROM group_members
            WHERE group_id = ? AND user_id = ?
            """,
            (group_id, user_id)
        ).fetchone()

        if membership is None:
            raise ValueError("You are not a member of this group")

        messages = connection.execute(
            """
            SELECT
                gm.id,
                gm.group_id,
                gm.sender_id,
                u.display_name AS sender_name,
                gm.content,
                gm.message_type,
                gm.created_at
            FROM group_messages gm
            JOIN users u ON u.id = gm.sender_id
            WHERE gm.group_id = ?
            ORDER BY gm.id DESC
            LIMIT ?
            """,
            (group_id, limit)
        ).fetchall()

        return [dict(message) for message in reversed(messages)]
