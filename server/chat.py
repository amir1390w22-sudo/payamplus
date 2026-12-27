
from server.database import get_connection


def get_or_create_conversation(user_one: int, user_two: int):
    if user_one == user_two:
        raise ValueError("You cannot chat with yourself")

    first_user = min(user_one, user_two)
    second_user = max(user_one, user_two)

    with get_connection() as connection:
        connection.execute(
            """
            INSERT OR IGNORE INTO conversations (user_one, user_two)
            VALUES (?, ?)
            """,
            (first_user, second_user)
        )

        conversation = connection.execute(
            """
            SELECT id FROM conversations
            WHERE user_one = ? AND user_two = ?
            """,
            (first_user, second_user)
        ).fetchone()

        return conversation["id"]


def send_message(sender_id: int, receiver_id: int, content: str):
    content = content.strip()

    if not content:
        raise ValueError("Message cannot be empty")

    if sender_id == receiver_id:
        raise ValueError("You cannot message yourself")

    with get_connection() as connection:
        receiver = connection.execute(
            "SELECT id FROM users WHERE id = ?",
            (receiver_id,)
        ).fetchone()

        if receiver is None:
            raise ValueError("Receiver not found")

    get_or_create_conversation(sender_id, receiver_id)

    with get_connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO messages
            (sender_id, receiver_id, content)
            VALUES (?, ?, ?)
            """,
            (sender_id, receiver_id, content)
        )

        return cursor.lastrowid


def get_messages(user_id: int, other_user_id: int, limit: int = 50):
    limit = max(1, min(limit, 100))

    with get_connection() as connection:
        messages = connection.execute(
            """
            SELECT id, sender_id, receiver_id,
                   content, message_type, created_at, is_read
            FROM messages
            WHERE
                (sender_id = ? AND receiver_id = ?)
                OR
                (sender_id = ? AND receiver_id = ?)
            ORDER BY id DESC
            LIMIT ?
            """,
            (
                user_id,
                other_user_id,
                other_user_id,
                user_id,
                limit
            )
        ).fetchall()

        return [dict(message) for message in reversed(messages)]


def mark_messages_as_read(user_id: int, other_user_id: int):
    with get_connection() as connection:
        connection.execute(
            """
            UPDATE messages
            SET is_read = 1
            WHERE sender_id = ?
            AND receiver_id = ?
            """,
            (other_user_id, user_id)
        )

        return True


def get_conversations(user_id: int):
    with get_connection() as connection:
        conversations = connection.execute(
            """
            SELECT
                c.id AS conversation_id,
                u.id AS other_user_id,
                u.display_name AS other_display_name,

                (
                    SELECT m.content
                    FROM messages m
                    WHERE
                        (m.sender_id = ? AND m.receiver_id = u.id)
                        OR
                        (m.sender_id = u.id AND m.receiver_id = ?)
                    ORDER BY m.id DESC
                    LIMIT 1
                ) AS last_message,

                (
                    SELECT m.created_at
                    FROM messages m
                    WHERE
                        (m.sender_id = ? AND m.receiver_id = u.id)
                        OR
                        (m.sender_id = u.id AND m.receiver_id = ?)
                    ORDER BY m.id DESC
                    LIMIT 1
                ) AS last_message_at,

                (
                    SELECT COUNT(*)
                    FROM messages m
                    WHERE
                        m.sender_id = u.id
                        AND m.receiver_id = ?
                        AND m.is_read = 0
                ) AS unread_count,

                (
                    SELECT MAX(m.id)
                    FROM messages m
                    WHERE
                        (m.sender_id = ? AND m.receiver_id = u.id)
                        OR
                        (m.sender_id = u.id AND m.receiver_id = ?)
                ) AS last_message_id

            FROM conversations c

            JOIN users u ON u.id = CASE
                WHEN c.user_one = ? THEN c.user_two
                ELSE c.user_one
            END

            WHERE c.user_one = ? OR c.user_two = ?

            ORDER BY last_message_id DESC
            """,
            (
                user_id,
                user_id,
                user_id,
                user_id,
                user_id,
                user_id,
                user_id,
                user_id,
                user_id,
                user_id
            )
        ).fetchall()

        return [dict(conversation) for conversation in conversations]
