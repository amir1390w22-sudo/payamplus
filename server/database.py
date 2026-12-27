
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATABASE_DIR = BASE_DIR / "database"
DATABASE_FILE = DATABASE_DIR / "payamplus.db"

DATABASE_DIR.mkdir(parents=True, exist_ok=True)


def get_connection():
    connection = sqlite3.connect(DATABASE_FILE)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database():
    with get_connection() as connection:

        # Users
        connection.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                display_name TEXT NOT NULL DEFAULT '',
                profile_image TEXT,
                about TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(users)"
            ).fetchall()
        }

        if "display_name" not in columns:
            connection.execute("""
                ALTER TABLE users
                ADD COLUMN display_name TEXT NOT NULL DEFAULT ''
            """)

        if "profile_image" not in columns:
            connection.execute("""
                ALTER TABLE users
                ADD COLUMN profile_image TEXT
            """)

        if "about" not in columns:
            connection.execute("""
                ALTER TABLE users
                ADD COLUMN about TEXT DEFAULT ''
            """)

        # Private messages
        connection.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sender_id INTEGER NOT NULL,
                receiver_id INTEGER NOT NULL,
                content TEXT NOT NULL,
                message_type TEXT DEFAULT 'text',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                is_read INTEGER DEFAULT 0,
                FOREIGN KEY(sender_id) REFERENCES users(id),
                FOREIGN KEY(receiver_id) REFERENCES users(id)
            )
        """)

        # Private conversations
        connection.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_one INTEGER NOT NULL,
                user_two INTEGER NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(user_one, user_two),
                FOREIGN KEY(user_one) REFERENCES users(id),
                FOREIGN KEY(user_two) REFERENCES users(id)
            )
        """)

        # Groups
        connection.execute("""
            CREATE TABLE IF NOT EXISTS groups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT DEFAULT '',
                creator_id INTEGER NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(creator_id) REFERENCES users(id)
            )
        """)

        # Group members
        connection.execute("""
            CREATE TABLE IF NOT EXISTS group_members (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                role TEXT NOT NULL DEFAULT 'member',
                joined_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(group_id, user_id),
                FOREIGN KEY(group_id) REFERENCES groups(id)
                    ON DELETE CASCADE,
                FOREIGN KEY(user_id) REFERENCES users(id)
                    ON DELETE CASCADE
            )
        """)

        # Group messages
        connection.execute("""
            CREATE TABLE IF NOT EXISTS group_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_id INTEGER NOT NULL,
                sender_id INTEGER NOT NULL,
                content TEXT NOT NULL,
                message_type TEXT DEFAULT 'text',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(group_id) REFERENCES groups(id)
                    ON DELETE CASCADE,
                FOREIGN KEY(sender_id) REFERENCES users(id)
            )
        """)

        # Channels
        connection.execute("""
            CREATE TABLE IF NOT EXISTS channels (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT DEFAULT '',
                creator_id INTEGER NOT NULL,
                is_public INTEGER NOT NULL DEFAULT 1,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(creator_id) REFERENCES users(id)
            )
        """)

        # Channel members / subscribers
        connection.execute("""
            CREATE TABLE IF NOT EXISTS channel_members (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                channel_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                role TEXT NOT NULL DEFAULT 'member',
                joined_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(channel_id, user_id),
                FOREIGN KEY(channel_id) REFERENCES channels(id)
                    ON DELETE CASCADE,
                FOREIGN KEY(user_id) REFERENCES users(id)
                    ON DELETE CASCADE
            )
        """)

        # Channel posts
        connection.execute("""
            CREATE TABLE IF NOT EXISTS channel_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                channel_id INTEGER NOT NULL,
                sender_id INTEGER NOT NULL,
                content TEXT NOT NULL,
                message_type TEXT DEFAULT 'text',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(channel_id) REFERENCES channels(id)
                    ON DELETE CASCADE,
                FOREIGN KEY(sender_id) REFERENCES users(id)
            )
        """)

        # Indexes
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_messages_conversation
            ON messages(sender_id, receiver_id, id)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_group_members_user
            ON group_members(user_id, group_id)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_group_messages
            ON group_messages(group_id, id)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_channel_members_user
            ON channel_members(user_id, channel_id)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_channel_messages
            ON channel_messages(channel_id, id)
        """)

        connection.commit()


if __name__ == "__main__":
    initialize_database()
    print("PayamPlus database updated successfully!")
    print(DATABASE_FILE)
