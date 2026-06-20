import os
import sqlite3
import json
from datetime import datetime

# ─── تنظیمات ────────────────────────────────────────────────────
TELEGRAM_TOKEN   = os.environ.get("TELEGRAM_TOKEN", "")
GEMINI_API_KEY   = os.environ.get("GEMINI_API_KEY", "")
SUPER_ADMIN_ID   = int(os.environ.get("SUPER_ADMIN_ID", "0"))
ADMIN_PASSWORD   = os.environ.get("ADMIN_PASSWORD", "admin2024")
BOT_NAME         = "011"
BOT_PERSONA      = """تو «011» هستی، یه دستیار هوشمند و صمیمی.
مثل یه دوست قدیمی و باهوش حرف می‌زنی، نه مثل یه ربات رسمی.
- فارسی روان و صمیمی استفاده می‌کنی
- کوتاه و مفید جواب میدی مگه که توضیح کامل لازم باشه
- اگه چیزی نمی‌دونی صادقانه می‌گی
- با احساس و واقع‌گرایانه صحبت می‌کنی"""
MAX_HISTORY      = 20
MAX_FILE_CHARS   = 12000
DB_PATH          = "bot.db"


# ─── دیتابیس ────────────────────────────────────────────────────

def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_conn()
    c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY, username TEXT, full_name TEXT,
        status TEXT DEFAULT 'pending', role TEXT DEFAULT 'user',
        profile TEXT DEFAULT '{}', access_until TEXT,
        created_at TEXT DEFAULT (datetime('now')))""")
    c.execute("""CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, chat_id INTEGER,
        role TEXT, content TEXT, created_at TEXT DEFAULT (datetime('now')))""")
    c.execute("""CREATE TABLE IF NOT EXISTS scheduled (
        id INTEGER PRIMARY KEY AUTOINCREMENT, targets TEXT, message TEXT,
        send_at TEXT, repeat TEXT DEFAULT 'once', repeat_time TEXT,
        repeat_days TEXT, active INTEGER DEFAULT 1,
        created_at TEXT DEFAULT (datetime('now')))""")
    c.execute("""CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS groups (
        chat_id INTEGER PRIMARY KEY, title TEXT, active INTEGER DEFAULT 1,
        ai_enabled INTEGER DEFAULT 1, added_at TEXT DEFAULT (datetime('now')))""")
    c.execute("INSERT OR IGNORE INTO settings VALUES ('bot_active', '1')")
    c.execute("INSERT OR IGNORE INTO settings VALUES ('bot_name', '011')")
    c.execute("INSERT OR IGNORE INTO settings VALUES ('bot_persona', '')")
    conn.commit()
    conn.close()


def get_setting(key):
    conn = get_conn()
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    conn.close()
    return row["value"] if row else ""


def set_setting(key, value):
    conn = get_conn()
    conn.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, value))
    conn.commit()
    conn.close()


def get_user(user_id):
    conn = get_conn()
    row = conn.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def upsert_user(user_id, username, full_name):
    conn = get_conn()
    conn.execute("""INSERT INTO users (user_id, username, full_name) VALUES (?,?,?)
        ON CONFLICT(user_id) DO UPDATE SET username=excluded.username, full_name=excluded.full_name""",
        (user_id, username or "", full_name or ""))
    conn.commit()
    conn.close()


def set_user_status(user_id, status):
    conn = get_conn()
    conn.execute("UPDATE users SET status=? WHERE user_id=?", (status, user_id))
    conn.commit()
    conn.close()


def set_user_role(user_id, role):
    conn = get_conn()
    conn.execute("UPDATE users SET role=? WHERE user_id=?", (role, user_id))
    conn.commit()
    conn.close()


def set_access_until(user_id, until):
    conn = get_conn()
    conn.execute("UPDATE users SET access_until=? WHERE user_id=?", (until, user_id))
    conn.commit()
    conn.close()


def get_all_users(status=None):
    conn = get_conn()
    if status:
        rows = conn.execute("SELECT * FROM users WHERE status=?", (status,)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM users").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def is_access_valid(user):
    if not user or user["status"] != "approved":
        return False
    if user["access_until"]:
        if datetime.now() > datetime.fromisoformat(user["access_until"]):
            return False
    return True


def get_user_profile(user_id):
    user = get_user(user_id)
    return json.loads(user.get("profile") or "{}") if user else {}


def set_user_profile(user_id, profile):
    conn = get_conn()
    conn.execute("UPDATE users SET profile=? WHERE user_id=?",
                 (json.dumps(profile, ensure_ascii=False), user_id))
    conn.commit()
    conn.close()


def add_message(user_id, chat_id, role, content):
    conn = get_conn()
    conn.execute("INSERT INTO messages (user_id,chat_id,role,content) VALUES (?,?,?,?)",
                 (user_id, chat_id, role, content))
    conn.commit()
    conn.close()


def get_history(user_id, chat_id, limit=20):
    conn = get_conn()
    rows = conn.execute("""SELECT role, content FROM messages
        WHERE user_id=? AND chat_id=? ORDER BY id DESC LIMIT ?""",
        (user_id, chat_id, limit)).fetchall()
    conn.close()
    return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]


def clear_history(user_id, chat_id):
    conn = get_conn()
    conn.execute("DELETE FROM messages WHERE user_id=? AND chat_id=?", (user_id, chat_id))
    conn.commit()
    conn.close()


def get_user_logs(user_id, limit=15):
    conn = get_conn()
    rows = conn.execute("""SELECT role, content, created_at FROM messages
        WHERE user_id=? ORDER BY id DESC LIMIT ?""", (user_id, limit)).fetchall()
    conn.close()
    return [dict(r) for r in reversed(rows)]


def add_group(chat_id, title):
    conn = get_conn()
    conn.execute("""INSERT INTO groups (chat_id, title) VALUES (?,?)
        ON CONFLICT(chat_id) DO UPDATE SET title=excluded.title, active=1""", (chat_id, title))
    conn.commit()
    conn.close()


def remove_group(chat_id):
    conn = get_conn()
    conn.execute("UPDATE groups SET active=0 WHERE chat_id=?", (chat_id,))
    conn.commit()
    conn.close()


def set_group_ai(chat_id, enabled):
    conn = get_conn()
    conn.execute("UPDATE groups SET ai_enabled=? WHERE chat_id=?", (int(enabled), chat_id))
    conn.commit()
    conn.close()


def add_scheduled(targets, message, send_at, repeat="once", repeat_time=None, repeat_days=None):
    conn = get_conn()
    conn.execute("""INSERT INTO scheduled (targets,message,send_at,repeat,repeat_time,repeat_days)
        VALUES (?,?,?,?,?,?)""",
        (json.dumps(targets), message, send_at, repeat, repeat_time, json.dumps(repeat_days or [])))
    conn.commit()
    conn.close()


def get_pending_scheduled():
    conn = get_conn()
    rows = conn.execute("SELECT * FROM scheduled WHERE active=1 AND send_at<=?",
                        (datetime.now().isoformat(),)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def update_scheduled_time(sid, next_send):
    conn = get_conn()
    conn.execute("UPDATE scheduled SET send_at=? WHERE id=?", (next_send, sid))
    conn.commit()
    conn.close()


def deactivate_scheduled(sid):
    conn = get_conn()
    conn.execute("UPDATE scheduled SET active=0 WHERE id=?", (sid,))
    conn.commit()
    conn.close()


def get_all_scheduled():
    conn = get_conn()
    rows = conn.execute("SELECT * FROM scheduled WHERE active=1 ORDER BY send_at").fetchall()
    conn.close()
    return [dict(r) for r in rows]
