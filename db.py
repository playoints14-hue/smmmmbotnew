"""ডাটাবেস (SQLite)। সব টেবিল, সেটিং, ইউজার, সার্ভিস, অর্ডার, রিডিম কোড ও রিলিজ এখানে।"""
import os
import re
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone

from config import *  # noqa: F401,F403

TZ = timezone(timedelta(hours=6))  # বাংলাদেশ সময়


# ============================================================
# সময়
# ============================================================
def now_dt():
    return datetime.now(TZ)


def now_str():
    return now_dt().strftime("%d %b %Y, %I:%M %p")


def parse_dt(s):
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(str(s))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=TZ)


def fmt_time(s):
    dt = parse_dt(s)
    return dt.astimezone(TZ).strftime("%d %b %Y, %I:%M %p") if dt else "—"


# ============================================================
# সংযোগ ও স্কিমা
# ============================================================
def db():
    folder = os.path.dirname(DB_PATH)
    if folder:
        os.makedirs(folder, exist_ok=True)
    c = sqlite3.connect(DB_PATH, timeout=30, isolation_level=None, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


@contextmanager
def tx():
    """একসাথে একাধিক লেখা: সব হবে নয়তো কিছুই না।"""
    c = db()
    try:
        c.execute("BEGIN IMMEDIATE")
        yield c
        c.execute("COMMIT")
    except Exception:
        try:
            c.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        c.close()


SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY, username TEXT, first_name TEXT, last_name TEXT,
    balance REAL NOT NULL DEFAULT 0, lang TEXT, is_banned INTEGER NOT NULL DEFAULT 0,
    banned_until TEXT, voice INTEGER, joined TEXT);
CREATE TABLE IF NOT EXISTS categories (
    name TEXT PRIMARY KEY, refill_days INTEGER NOT NULL DEFAULT 0, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS services (
    key TEXT PRIMARY KEY, seq INTEGER, name TEXT NOT NULL, platform TEXT, panel_id TEXT,
    price REAL NOT NULL DEFAULT 0, min_qty INTEGER NOT NULL DEFAULT 100, max_qty INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1, emoji TEXT, photo_id TEXT, dripfeed INTEGER NOT NULL DEFAULT 0,
    created TEXT);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, service_key TEXT, service_name TEXT, link TEXT,
    quantity INTEGER, cost REAL, panel_order TEXT, display_no TEXT, status TEXT NOT NULL DEFAULT 'placed',
    final TEXT, checked TEXT, refill_id TEXT, runs INTEGER, interval_min INTEGER, created TEXT);
CREATE TABLE IF NOT EXISTS txs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, kind TEXT, amount REAL, note TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS codes (
    code TEXT PRIMARY KEY, amount REAL, max_uses INTEGER NOT NULL DEFAULT 0,
    used_count INTEGER NOT NULL DEFAULT 0, active INTEGER NOT NULL DEFAULT 1, created TEXT);
CREATE TABLE IF NOT EXISTS code_uses (
    code TEXT, user_id INTEGER, created TEXT, PRIMARY KEY (code, user_id));
CREATE TABLE IF NOT EXISTS favs (user_id INTEGER, key TEXT, PRIMARY KEY (user_id, key));
CREATE TABLE IF NOT EXISTS releases (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, note TEXT, created TEXT,
    announced INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS allowed (username TEXT PRIMARY KEY);
CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id);
CREATE INDEX IF NOT EXISTS idx_orders_panel ON orders(panel_order);
CREATE INDEX IF NOT EXISTS idx_services_platform ON services(platform);
"""


def init_db():
    with closing(db()) as c:
        c.executescript(SCHEMA)


# ============================================================
# সেটিং
# ============================================================
def get_setting(key):
    with closing(db()) as c:
        row = c.execute("SELECT v FROM settings WHERE k=?", (key,)).fetchone()
    return row["v"] if row else None


def set_setting(key, value):
    with closing(db()) as c:
        if value is None:
            c.execute("DELETE FROM settings WHERE k=?", (key,))
        else:
            c.execute("INSERT INTO settings(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
                      (key, str(value)))


def brand():
    return (get_setting("brand_name") or "").strip()


def support_username():
    return (get_setting("support_username") or get_setting("support") or "").strip().lstrip("@")


def _channel(key):
    v = (get_setting(key) or "").strip()
    return None if v.lower() in ("", "off") else v


def channel_setting(kind):
    return _channel(f"channel_{kind}")


def join_channel():
    return _channel("join_channel")


def join_link():
    return (get_setting("join_link") or "").strip() or None


def is_private():
    return get_setting("private_mode") == "1"


def set_private(on):
    set_setting("private_mode", "1" if on else "0")


def auto_add_on():
    return get_setting("auto_add") == "1"


def sync_markup():
    try:
        return float(get_setting("sync_markup") or 50)
    except ValueError:
        return 50.0


# ---------- অনুমোদিত ইউজারনেম (প্রাইভেট মোড) ----------
_UNAME = re.compile(r"[a-z][a-z0-9_]{4,31}")


def allowed_list():
    with closing(db()) as c:
        return [r["username"] for r in c.execute("SELECT username FROM allowed ORDER BY username")]


def is_allowed_username(name):
    if not name:
        return False
    with closing(db()) as c:
        return c.execute("SELECT 1 FROM allowed WHERE username=?", (name.lower(),)).fetchone() is not None


def allow_usernames(names):
    added = invalid = 0
    with closing(db()) as c:
        for n in names:
            n = n.strip().lstrip("@").lower()
            if not _UNAME.fullmatch(n):
                invalid += 1
                continue
            added += c.execute("INSERT OR IGNORE INTO allowed(username) VALUES(?)", (n,)).rowcount
    return added, invalid


def disallow_usernames(names):
    removed = 0
    with closing(db()) as c:
        for n in names:
            removed += c.execute("DELETE FROM allowed WHERE username=?", (n.strip().lstrip("@").lower(),)).rowcount
    return removed


# ============================================================
# ইউজার
# ============================================================
def upsert_user(u):
    with closing(db()) as c:
        c.execute(
            "INSERT INTO users(id, username, first_name, last_name, joined) VALUES(?,?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET username=excluded.username, first_name=excluded.first_name, "
            "last_name=excluded.last_name",
            (u.id, u.username, u.first_name, u.last_name, now_dt().isoformat()))


def get_user(uid):
    with closing(db()) as c:
        return c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()


def full_name(row):
    if row is None:
        return "—"
    name = " ".join(p for p in (row["first_name"], row["last_name"]) if p).strip()
    return name or (f"@{row['username']}" if row["username"] else str(row["id"]))


def find_user(text):
    t = (text or "").strip()
    if not t:
        return None
    with closing(db()) as c:
        if re.fullmatch(r"-?\d+", t):
            row = c.execute("SELECT * FROM users WHERE id=?", (int(t),)).fetchone()
            if row:
                return row
        return c.execute("SELECT * FROM users WHERE lower(username)=?", (t.lstrip("@").lower(),)).fetchone()


def all_users():
    with closing(db()) as c:
        return c.execute("SELECT * FROM users ORDER BY joined").fetchall()


def audience_ids():
    with closing(db()) as c:
        return [r["id"] for r in c.execute("SELECT id FROM users WHERE is_banned=0 ORDER BY joined")]


def user_lang(uid):
    row = get_user(uid)
    return row["lang"] if row and row["lang"] else None


def set_lang(uid, code):
    with closing(db()) as c:
        c.execute("UPDATE users SET lang=? WHERE id=?", (code, uid))


def voice_pref(uid):
    row = get_user(uid)
    return row["voice"] if row else None


def set_voice_pref(uid, on):
    with closing(db()) as c:
        c.execute("UPDATE users SET voice=? WHERE id=?", (1 if on else 0, uid))


def set_ban(uid, until_iso, flag):
    with closing(db()) as c:
        c.execute("UPDATE users SET is_banned=?, banned_until=? WHERE id=?", (int(flag), until_iso, uid))


def status_key(row):
    if row["is_banned"]:
        return "st_banned_temp" if row["banned_until"] else "st_banned_perm"
    return "st_active"


# ============================================================
# ব্যালেন্স ও লেনদেন
# ============================================================
def adjust_balance(uid, amount, kind, note=""):
    with tx() as c:
        c.execute("UPDATE users SET balance = balance + ? WHERE id=?", (amount, uid))
        c.execute("INSERT INTO txs(user_id, kind, amount, note, created) VALUES(?,?,?,?,?)",
                  (uid, kind, amount, note, now_dt().isoformat()))


def charge_order(uid, cost):
    """ব্যালেন্স থাকলে কেটে True দেয়। একই স্টেটমেন্টে যাচাই ও কাটা, তাই ডাবল খরচ হয় না।"""
    with closing(db()) as c:
        done = c.execute("UPDATE users SET balance = balance - ? WHERE id=? AND balance >= ?",
                         (cost, uid, cost)).rowcount
        if done:
            c.execute("INSERT INTO txs(user_id, kind, amount, note, created) VALUES(?,?,?,?,?)",
                      (uid, "order", -cost, "অর্ডার", now_dt().isoformat()))
    return bool(done)


def user_stats(uid):
    with closing(db()) as c:
        dep = c.execute("SELECT COALESCE(SUM(amount),0) FROM txs WHERE user_id=? AND kind='deposit'", (uid,)).fetchone()[0]
        red = c.execute("SELECT COALESCE(SUM(amount),0) FROM txs WHERE user_id=? AND kind='redeem'", (uid,)).fetchone()[0]
        n, spent = c.execute("SELECT COUNT(*), COALESCE(SUM(cost),0) FROM orders WHERE user_id=? AND status='placed'",
                             (uid,)).fetchone()
    return {"deposits": dep, "redeems": red, "orders": n, "spent": spent}


_VIP = [(10000, "👑 VIP Diamond"), (2000, "🥇 VIP Gold"), (500, "🥈 VIP Silver"), (0, "🥉 Member")]


def vip_line(uid):
    spent = user_stats(uid)["spent"]
    for need, label in _VIP:
        if spent >= need:
            return label
    return _VIP[-1][1]


def admin_stats():
    today = now_dt().date().isoformat()
    with closing(db()) as c:
        users = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        orders, spent = c.execute("SELECT COUNT(*), COALESCE(SUM(cost),0) FROM orders WHERE status='placed'").fetchone()
        n_today = c.execute("SELECT COUNT(*) FROM orders WHERE status='placed' AND created >= ?", (today,)).fetchone()[0]
    return users, orders, spent, n_today


# ============================================================
# রিডিম কোড
# ============================================================
def create_code(code, amount, max_uses):
    with closing(db()) as c:
        return c.execute("INSERT OR IGNORE INTO codes(code, amount, max_uses, created) VALUES(?,?,?,?)",
                         (code, amount, max_uses, now_dt().isoformat())).rowcount > 0


def list_codes():
    with closing(db()) as c:
        return c.execute("SELECT * FROM codes ORDER BY created DESC LIMIT 60").fetchall()


def deactivate_code(code):
    with closing(db()) as c:
        return c.execute("UPDATE codes SET active=0 WHERE code=? AND active=1", (code,)).rowcount > 0


def redeem(uid, code):
    """(অবস্থা, পরিমাণ): ok / already / expired / bad"""
    with tx() as c:
        row = c.execute("SELECT * FROM codes WHERE code=? AND active=1", (code,)).fetchone()
        if not row:
            return "bad", 0
        if row["max_uses"] and row["used_count"] >= row["max_uses"]:
            return "expired", 0
        if c.execute("SELECT 1 FROM code_uses WHERE code=? AND user_id=?", (code, uid)).fetchone():
            return "already", 0
        c.execute("INSERT INTO code_uses(code, user_id, created) VALUES(?,?,?)", (code, uid, now_dt().isoformat()))
        c.execute("UPDATE codes SET used_count = used_count + 1 WHERE code=?", (code,))
        c.execute("UPDATE users SET balance = balance + ? WHERE id=?", (row["amount"], uid))
        c.execute("INSERT INTO txs(user_id, kind, amount, note, created) VALUES(?,?,?,?,?)",
                  (uid, "redeem", row["amount"], f"কোড {code}", now_dt().isoformat()))
        return "ok", row["amount"]


# ============================================================
# ক্যাটাগরি
# ============================================================
def logo_key(name):
    return f"logo:{(name or '').lower()}"


def category_logo(name):
    return (get_setting(logo_key(name)) or "").strip() or None


def list_categories():
    with closing(db()) as c:
        return c.execute("SELECT * FROM categories WHERE active=1 ORDER BY rowid").fetchall()


def get_category(name):
    with closing(db()) as c:
        return c.execute("SELECT * FROM categories WHERE name=?", (name,)).fetchone()


def add_category(name, refill_days=0):
    """নতুন হলে True, আগে থেকে থাকলে আপডেট করে False।"""
    with closing(db()) as c:
        exists = c.execute("SELECT 1 FROM categories WHERE name=?", (name,)).fetchone()
        if exists:
            c.execute("UPDATE categories SET active=1, refill_days=? WHERE name=?", (refill_days, name))
            return False
        c.execute("INSERT INTO categories(name, refill_days) VALUES(?,?)", (name, refill_days))
        return True


def deactivate_category(name):
    with closing(db()) as c:
        c.execute("UPDATE categories SET active=0 WHERE name=?", (name,))


def set_category_refill(name, days):
    with closing(db()) as c:
        c.execute("UPDATE categories SET refill_days=? WHERE name=?", (days, name))


# ============================================================
# সার্ভিস
# ============================================================
def get_service(key):
    with closing(db()) as c:
        return c.execute("SELECT * FROM services WHERE key=?", (str(key),)).fetchone()


def list_services(platform=None, active_only=True):
    sql, args = "SELECT * FROM services WHERE 1=1", []
    if active_only:
        sql += " AND active=1"
    if platform is not None:
        sql += " AND platform=?"
        args.append(platform)
    with closing(db()) as c:
        return c.execute(sql + " ORDER BY seq", args).fetchall()


def add_service(name, cat, panel_id, price, min_qty, max_qty, photo_id=None, emoji=None):
    with tx() as c:
        seq = (c.execute("SELECT COALESCE(MAX(seq),0) FROM services").fetchone()[0]) + 1
        key = f"s{seq}"
        c.execute("INSERT INTO services(key, seq, name, platform, panel_id, price, min_qty, max_qty, emoji, photo_id, created) "
                  "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (key, seq, name, cat, str(panel_id), price, min_qty, max_qty, emoji or cat_emoji(cat),
                   photo_id, now_dt().isoformat()))
    return key


def deactivate_service(key):
    with closing(db()) as c:
        c.execute("UPDATE services SET active=0 WHERE key=?", (key,))


def set_service_price(key, price):
    with closing(db()) as c:
        c.execute("UPDATE services SET price=? WHERE key=?", (price, key))


def set_service_photo(key, file_id):
    with closing(db()) as c:
        c.execute("UPDATE services SET photo_id=? WHERE key=?", (file_id, key))


def service_title(srv):
    return f"{srv['emoji'] or cat_emoji(srv['platform'])} {srv['name']}".strip()


def toggle_fav(uid, key):
    with closing(db()) as c:
        if c.execute("DELETE FROM favs WHERE user_id=? AND key=?", (uid, key)).rowcount:
            return False
        c.execute("INSERT OR IGNORE INTO favs(user_id, key) VALUES(?,?)", (uid, key))
        return True


def is_fav(uid, key):
    with closing(db()) as c:
        return c.execute("SELECT 1 FROM favs WHERE user_id=? AND key=?", (uid, key)).fetchone() is not None


def fav_keys(uid):
    with closing(db()) as c:
        return {r["key"] for r in c.execute("SELECT key FROM favs WHERE user_id=?", (uid,))}


# ============================================================
# অর্ডার
# ============================================================
def order_prefixes():
    parts = [p.strip() for p in (get_setting("order_prefixes") or "54").split(",") if p.strip().isdigit()]
    return parts or ["54"]


def order_mode():
    return "panel" if get_setting("order_no_mode") == "panel" else "bot"


def make_display_no(seq, idx=0):
    pref = order_prefixes()
    return f"{pref[idx % len(pref)]}{int(seq):06d}"


def order_label(row):
    if order_mode() == "bot" and row["display_no"]:
        return row["display_no"]
    return str(row["panel_order"] or row["id"])


def save_order(uid, srv, link, qty, cost, panel_id):
    with tx() as c:
        seq = c.execute("SELECT COUNT(*) FROM orders").fetchone()[0] + 1
        cur = c.execute(
            "INSERT INTO orders(user_id, service_key, service_name, link, quantity, cost, panel_order, display_no, created) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (uid, srv["key"], srv["name"], link, qty, cost, str(panel_id), make_display_no(seq, seq),
             now_dt().isoformat()))
        oid = cur.lastrowid
        row = c.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
    return oid, order_label(row)


def get_order(oid):
    with closing(db()) as c:
        return c.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()


def find_order(text):
    t = (text or "").strip().lstrip("#")
    if not t:
        return None
    with closing(db()) as c:
        return c.execute("SELECT * FROM orders WHERE display_no=? OR panel_order=? ORDER BY id DESC LIMIT 1",
                         (t, t)).fetchone()


def user_orders(uid):
    with closing(db()) as c:
        return c.execute("SELECT * FROM orders WHERE user_id=? AND status='placed' ORDER BY id DESC LIMIT 10",
                         (uid,)).fetchall()


def set_refill(oid, refill_id):
    with closing(db()) as c:
        c.execute("UPDATE orders SET refill_id=? WHERE id=?", (refill_id, oid))


def refill_days_for(row):
    with closing(db()) as c:
        r = c.execute("SELECT c.refill_days AS d FROM services s JOIN categories c ON c.name = s.platform "
                      "WHERE s.key=?", (row["service_key"],)).fetchone()
    return int(r["d"]) if r and r["d"] else 0


def refill_deadline(row):
    created = parse_dt(row["created"])
    days = refill_days_for(row)
    return created + timedelta(days=days) if created and days else None


def refill_eligible(row):
    if row["refill_id"] or row["status"] != "placed" or row["final"] == "canceled":
        return False
    deadline = refill_deadline(row)
    return bool(deadline) and now_dt() <= deadline


# ============================================================
# রিলিজ (আপডেট নোটিশ)
# ============================================================
def add_release(name, note):
    with closing(db()) as c:
        return c.execute("INSERT INTO releases(name, note, created) VALUES(?,?,?)",
                         (name, note, now_dt().isoformat())).lastrowid


def get_release(rid):
    with closing(db()) as c:
        return c.execute("SELECT * FROM releases WHERE id=?", (rid,)).fetchone()


def latest_release():
    with closing(db()) as c:
        return c.execute("SELECT * FROM releases ORDER BY id DESC LIMIT 1").fetchone()


def unannounced_releases():
    with closing(db()) as c:
        return c.execute("SELECT * FROM releases WHERE announced=0 ORDER BY id").fetchall()


def mark_announced(rid):
    with closing(db()) as c:
        c.execute("UPDATE releases SET announced=1 WHERE id=?", (rid,))
