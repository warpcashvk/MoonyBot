"""Base de données SQLite de MoonyBot."""
import aiosqlite

from .config import DATA_DIR

DB_PATH = DATA_DIR / "moonybot.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS warns (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, mod_id INTEGER,
    reason TEXT, auto INTEGER DEFAULT 0, created_at INTEGER);
CREATE TABLE IF NOT EXISTS tempbans (user_id INTEGER PRIMARY KEY, until INTEGER, reason TEXT);
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, mod_id INTEGER,
    text TEXT, created_at INTEGER);
CREATE TABLE IF NOT EXISTS xp (
    user_id INTEGER PRIMARY KEY, xp INTEGER DEFAULT 0, level INTEGER DEFAULT 0,
    messages INTEGER DEFAULT 0, last_msg INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT, channel_id INTEGER, user_id INTEGER,
    type TEXT, status TEXT DEFAULT 'ouvert', claimed_by INTEGER,
    created_at INTEGER, closed_at INTEGER, closed_by INTEGER);
CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, data TEXT,
    status TEXT DEFAULT 'en attente', message_id INTEGER, reviewer_id INTEGER,
    created_at INTEGER);
CREATE TABLE IF NOT EXISTS suggestions (
    message_id INTEGER PRIMARY KEY, user_id INTEGER, text TEXT, status TEXT DEFAULT 'en attente');
CREATE TABLE IF NOT EXISTS suggestion_votes (
    message_id INTEGER, user_id INTEGER, vote INTEGER, PRIMARY KEY (message_id, user_id));
CREATE TABLE IF NOT EXISTS giveaways (
    message_id INTEGER PRIMARY KEY, channel_id INTEGER, prize TEXT, winners INTEGER,
    ends_at INTEGER, host_id INTEGER, ended INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS giveaway_entries (
    message_id INTEGER, user_id INTEGER, PRIMARY KEY (message_id, user_id));
CREATE TABLE IF NOT EXISTS profiles (
    user_id INTEGER PRIMARY KEY, pseudo TEXT, notes TEXT, updated_at INTEGER);
CREATE TABLE IF NOT EXISTS grade_links (
    user_id INTEGER PRIMARY KEY, pseudo TEXT NOT NULL UNIQUE COLLATE NOCASE, par INTEGER, created_at INTEGER,
    parti INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS daily_stats (
    day TEXT PRIMARY KEY, joins INTEGER DEFAULT 0, leaves INTEGER DEFAULT 0, messages INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS infractions (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, rule TEXT, content TEXT,
    channel_id INTEGER, mute INTEGER, created_at INTEGER);
CREATE TABLE IF NOT EXISTS temp_voice (channel_id INTEGER PRIMARY KEY, owner_id INTEGER);
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT, reporter_id INTEGER, target_id INTEGER,
    reason TEXT, link TEXT, status TEXT DEFAULT 'ouvert', message_id INTEGER,
    handler_id INTEGER, created_at INTEGER);
CREATE TABLE IF NOT EXISTS dash_access (
    user_id INTEGER PRIMARY KEY, added_by INTEGER, created_at INTEGER,
    totp TEXT, totp_ok INTEGER DEFAULT 0, totp_last INTEGER DEFAULT 0, last_ip TEXT, last_login INTEGER);
CREATE TABLE IF NOT EXISTS dash_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, action TEXT, detail TEXT, created_at INTEGER);
CREATE TABLE IF NOT EXISTS dash_templates (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, payload TEXT, author_id INTEGER, updated_at INTEGER);
CREATE TABLE IF NOT EXISTS dash_schedule (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, channel_id INTEGER, payload TEXT, next_at INTEGER,
    repeat TEXT DEFAULT 'none', author_id INTEGER, status TEXT DEFAULT 'prévu', info TEXT, created_at INTEGER);
CREATE TABLE IF NOT EXISTS dash_invites (
    id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT UNIQUE, pseudo TEXT, discord_name TEXT, created_by INTEGER,
    created_at INTEGER, expires_at INTEGER, status TEXT DEFAULT 'en attente', used_by INTEGER);
"""


class Database:
    def __init__(self):
        self.conn: aiosqlite.Connection | None = None

    async def connect(self):
        self.conn = await aiosqlite.connect(DB_PATH)
        self.conn.row_factory = aiosqlite.Row
        await self.conn.executescript(SCHEMA)
        await self.conn.commit()

    async def close(self):
        if self.conn:
            await self.conn.close()

    async def execute(self, sql: str, *args) -> int:
        cur = await self.conn.execute(sql, args)
        await self.conn.commit()
        return cur.lastrowid

    async def change(self, sql: str, *args) -> int:
        """Comme execute, mais renvoie le nombre de lignes modifiées (pour les actions à ne faire qu'une fois)."""
        cur = await self.conn.execute(sql, args)
        await self.conn.commit()
        return cur.rowcount

    async def fetchone(self, sql: str, *args):
        cur = await self.conn.execute(sql, args)
        return await cur.fetchone()

    async def fetchall(self, sql: str, *args):
        cur = await self.conn.execute(sql, args)
        return await cur.fetchall()

    async def get_setting(self, key: str, default=None):
        row = await self.fetchone("SELECT value FROM settings WHERE key=?", key)
        return row["value"] if row else default

    async def set_setting(self, key: str, value):
        await self.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value", key, str(value))

    async def bump_stat(self, day: str, field: str, n: int = 1):
        assert field in ("joins", "leaves", "messages")
        await self.execute(
            f"INSERT INTO daily_stats(day, {field}) VALUES(?, ?) "
            f"ON CONFLICT(day) DO UPDATE SET {field}={field}+?", day, n, n)
