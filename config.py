"""কনফিগ: সব গোপন তথ্য এনভায়রনমেন্ট ভ্যারিয়েবল থেকে আসে (কোডে টোকেন বসাবেন না)।"""
import os
import re


def _int(name, default=0):
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
ADMIN_ID = _int("ADMIN_ID")
PANEL_API_URL = os.environ.get("PANEL_API_URL", "")
PANEL_API_KEY = os.environ.get("PANEL_API_KEY", "")

DATA_DIR = os.path.abspath(os.environ.get("DATA_DIR") or "data")
DB_PATH = os.environ.get("DB_PATH") or os.path.join(DATA_DIR, "bot.db")

CURRENCY = os.environ.get("CURRENCY", "৳")
MEMBER_CACHE_SECONDS = 300
DIV = "┈" * 20

PER = 8                      # প্রতি পেজে বাটন সংখ্যা
QTY_PRESETS = [100, 500, 1000, 2000, 5000, 10000, 50000, 100000]
EMOJI_CHOICES = ["🛍", "👁", "👍", "❤️", "🔥", "⭐", "💎", "🚀", "👥", "💬", "📈", "🎯",
                 "⚡", "🎁", "🏆", "🌟", "🔔", "📣", "🎬", "🎵", "📸", "💯", "✅", "🟢"]

# ---------- প্ল্যাটফর্ম চেনা (ক্যাটাগরির নাম থেকে) ----------
PLATFORMS = ["telegram", "facebook", "instagram", "youtube", "tiktok", "whatsapp", "imo", "twitter"]
_PLATFORM_WORDS = {
    "telegram": ("telegram", "tg"),
    "facebook": ("facebook", "fb"),
    "instagram": ("instagram", "insta", "ig"),
    "youtube": ("youtube", "yt"),
    "tiktok": ("tiktok",),
    "whatsapp": ("whatsapp", "wa"),
    "imo": ("imo",),
    "twitter": ("twitter", "x"),
}
_PLATFORM_EMOJI = {"telegram": "✈️", "facebook": "📘", "instagram": "📸", "youtube": "▶️", "tiktok": "🎵",
                   "whatsapp": "💬", "imo": "📞", "twitter": "🐦", "others": "📦"}


def platform_of(name):
    low = (name or "").lower()
    for plat, words in _PLATFORM_WORDS.items():
        for w in words:
            if re.search(rf"(?<![a-z0-9]){re.escape(w)}(?![a-z0-9])", low):
                return plat
    return "others"


def platform_emoji(plat):
    return _PLATFORM_EMOJI.get(plat, "📦")


def cat_emoji(name):
    return platform_emoji(platform_of(name))
