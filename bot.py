import asyncio
import html
import json
import random
import logging
import os
import re
import shutil
import sqlite3
import time
from contextlib import closing
from datetime import timedelta

import httpx
from telegram import (
    BotCommand,
    BotCommandScopeChat,
    CopyTextButton,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LinkPreviewOptions,
    Update,
)
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram.ext import (
    Application,
    ApplicationHandlerStop,
    CallbackQueryHandler,
    ChatMemberHandler,
    CommandHandler,
    ContextTypes,
    Defaults,
    MessageHandler,
    TypeHandler,
    filters,
)

from config import *  # noqa: F401,F403  (BOT_TOKEN, ADMIN_ID, USER_CHANNEL ... )
from db import *  # noqa: F401,F403
from i18n import both, fancy, tr
from extra import *  # noqa
from extra import M
import sys
import updater
import ui
from keepalive import start_keepalive
from logo import make_logo_png
from media import LABELS, SCREENS, clear_voice, image_ref, screen_default, set_image, set_voice_media, voice_ref

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("sp-panel")

ADMIN_PREFIXES = ("adm:", "cat:", "catrefill:", "catlogo:", "catsvc:", "catdel:", "newcat_refill:",
                  "chset:", "gen:", "svcprice:", "svcdel:", "svcphoto:", "svcemo:",
                  "imp:", "al:", "drip:", "scr:", "imgset:", "imgdel:", "voiceset:", "voicedel:", "svcvoice:")


# ============================================================
# Basic helpers
# ============================================================
def h(text):
    return html.escape(str(text))


def fmt(x):
    s = f"{x:.6f}".rstrip("0").rstrip(".")
    return s or "0"


def money(x):
    return f"{CURRENCY}{fmt(x)}"


def btn(text, data):
    return b(text, data)


def copy_btn(text, value):
    return InlineKeyboardButton(text, copy_text=CopyTextButton(text=str(value)))


def card(title, body, hint=None, icon="💠", lang="bn"):
    """সব বার্তার একই ডিজাইন: আইকন + শিরোনাম + ডিভাইডার + ব্লককোট বডি।
    ইংরেজিতে শিরোনাম বোল্ড ফন্টে দেখায়।"""
    t = h(fancy(title) if lang == "en" else title)
    out = f"{icon} <b>{t}</b> ✦\n{DIV}\n<blockquote>{body}</blockquote>"
    if hint:
        out += f"\n💡 <i>{hint}</i>"
    return out


def data_of(q):
    try:
        return (q.data or "")[:60]
    except Exception:
        return ""


def is_admin_id(uid):
    return uid == ADMIN_ID


def is_admin(update):
    u = update.effective_user
    return bool(u) and is_admin_id(u.id)


def admin_only(func):
    async def wrapper(update, context):
        if not is_admin(update):
            return
        return await func(update, context)
    return wrapper


def L(uid):
    """ইউজারের ভাষা। অ্যাডমিনসহ যাদের সেট নেই, তাদের জন্য বাংলা।"""
    return user_lang(uid) or "bn"


# ============================================================
# Panel API
# ============================================================
async def panel(params):
    data = {"key": PANEL_API_KEY, **params}
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.post(PANEL_API_URL, data=data)
    try:
        return r.json()
    except ValueError:
        return {"error": r.text[:200]}


# ============================================================
# Channels & membership
# ============================================================
def target_value(v):
    v = str(v).strip()
    return int(v) if re.fullmatch(r"-?\d+", v) else v


def normalize_channel_input(text):
    t = text.strip()
    if re.fullmatch(r"-?\d+", t):
        return t
    t = t.split("t.me/", 1)[-1].split("/", 1)[0]
    return "@" + t.lstrip("@")


def parse_link_target(link):
    m = re.search(r"t\.me/c/(\d+)", link or "")
    if m:
        return None, int(f"-100{m.group(1)}")
    m = re.search(r"t\.me/([A-Za-z][A-Za-z0-9_]{3,})", link or "")
    if m and m.group(1).lower() not in ("joinchat", "share", "addstickers", "s"):
        return m.group(1), None
    return None, None


async def describe_link_channel(context, link):
    username, chat_id = parse_link_target(link)
    if not username and not chat_id:
        return "শনাক্ত করা যায়নি"
    cid = chat_id
    if username:
        url = f"https://t.me/{username}"
        try:
            cid = (await context.bot.get_chat(f"@{username}")).id
        except Exception:
            cid = None
        name = f"@{username}"
    else:
        url = f"https://t.me/c/{str(chat_id)[4:]}"
        name = "প্রাইভেট চ্যানেল"
    idline = f"<code>{cid}</code>" if cid else "পাওয়া যায়নি"
    return f"{h(name)} · {idline}"


async def send_safe(context, target, text):
    try:
        await context.bot.send_message(target_value(target), text,
                                       link_preview_options=LinkPreviewOptions(is_disabled=True))
    except Exception as e:
        log.error("channel post to %s failed: %s", target, e)
        await notify_user(context, ADMIN_ID, card(
            "চ্যানেলে বার্তা যায়নি",
            f"লক্ষ্য: <code>{h(target)}</code>\nকারণ: {h(e)}\n\n"
            "বটকে ওই চ্যানেলের অ্যাডমিন বানান (মেসেজ পাঠানোর অনুমতিসহ)।", icon="⚠️"))


def user_channel_text(label, user, srv, link, qty, cost, when, lang="bn"):
    """চ্যানেল ১ (সকল ইউজার): পোস্ট ক্রেতার নিজের ভাষায়। লিংক লুকানো থাকে।"""
    who = f"<code>{user['id']}</code>"  # পাবলিক চ্যানেলে ইউজারনেম নয়, শুধু আইডি
    return (
        f"{tr(lang, 'ch_new_order')}\n"
        f"{DIV}\n"
        f"{tr(lang, 'ch_order_no')}: <code>{h(label)}</code>\n"
        f"{tr(lang, 'ch_buyer')}: {who}\n"
        f"<blockquote>{tr(lang, 'ch_category')}: <b>{h(srv['platform'] or '—')}</b>\n"
        f"{tr(lang, 'ch_service')}: <b>{h(srv['name'])}</b>\n"
        f"{tr(lang, 'ch_link')}: {tr(lang, 'ch_link_hidden')}\n"
        f"{tr(lang, 'ch_qty')}: <b>{qty}</b></blockquote>\n"
        f"{tr(lang, 'ch_cost')}: <b>{money(cost)}</b>\n"
        f"{tr(lang, 'ch_time')}: {h(when)}"
    )


def admin_channel_text(label, panel_id, user, srv, link, qty, cost, when, chan_line, balance):
    """চ্যানেল ২ (শুধু অ্যাডমিন): ইউজারনেম/আইডি, প্যানেল অর্ডার আইডি, পূর্ণ লিংক ও বিবরণ।"""
    if user["username"]:
        who = f"@{h(user['username'])}"
        if user["id"]:
            who += f"  ·  <code>{user['id']}</code>"
    else:
        who = f"<code>{user['id']}</code>"
    return (
        "📑 <b>বিস্তারিত অর্ডার রিপোর্ট  ·  Order report</b>\n"
        f"{DIV}\n"
        f"👤 ইউজার: {who}\n"
        f"🔢 ওয়ার্ডার আইডি: <code>{h(panel_id)}</code>\n"
        f"🧾 বট নম্বর: <code>{h(label)}</code>\n"
        f"<blockquote>📂 ক্যাটাগরি: <b>{h(srv['platform'] or '—')}</b>\n"
        f"🛍 সার্ভিস: <b>{h(srv['name'])}</b>  ·  আইডি <code>{h(srv['panel_id'])}</code>\n"
        f"🔗 লিংক: {h(link)}\n"
        f"📊 কোয়ান্টিটি: <b>{qty}</b></blockquote>\n"
        f"💵 মূল্য: <b>{money(cost)}</b>\n"
        f"💰 ইউজারের বাকি ব্যালেন্স: {money(balance)}\n"
        f"📢 লিংকের চ্যানেল: {chan_line}\n"
        f"🕒 সময়: {h(when)}"
    )


async def post_order_channels(context, label, user, srv, link, qty, cost, panel_id):
    when = now_str()
    public = channel_setting("public")
    detail = channel_setting("detail")
    if public:
        buyer_lang = user_lang(user["id"]) or "bn"
        await send_safe(context, public, user_channel_text(label, user, srv, link, qty, cost, when, buyer_lang))
    if detail:
        chan_line = await describe_link_channel(context, link)
        bal = get_user(user["id"])["balance"]
        await send_safe(context, detail,
                        admin_channel_text(label, panel_id, user, srv, link, qty, cost, when, chan_line, bal))


_member_cache = {}


async def is_member(bot, uid):
    chan = join_channel()
    if not chan:
        return True
    cached = _member_cache.get(uid)
    if cached and time.time() - cached[1] < MEMBER_CACHE_SECONDS:
        return cached[0]
    try:
        m = await bot.get_chat_member(target_value(chan), uid)
        ok = m.status in ("creator", "administrator", "member") or (
            m.status == "restricted" and bool(getattr(m, "is_member", False)))
    except Exception as e:
        log.warning("join check failed (allowing this time): %s", e)
        return True
    _member_cache[uid] = (ok, time.time())
    return ok


def join_markup():
    rows = []
    link = join_link()
    if link:
        rows.append([InlineKeyboardButton("🔗 চ্যানেলে জয়েন · Join channel", url=link)])
    rows.append([btn(tr("bn", "btn_joined"), "joincheck")])
    return InlineKeyboardMarkup(rows)


JOIN_TEXT = card(tr("bn", "join_title"), both("join_body"), icon="🔐")
LANG_TEXT = card(tr("bn", "lang_title"), both("lang_body"), icon="🌐")


def lang_markup():
    return InlineKeyboardMarkup([[
        btn(tr("bn", "btn_lang_bn"), "lang:bn"),
        btn(tr("bn", "btn_lang_en"), "lang:en"),
    ]])


# ============================================================
# UI builders
# ============================================================
def menu_rows(lang):
    return [[btn(tr(lang, "btn_balance"), "balance"), btn(tr(lang, "btn_deposit"), "deposit")],
            [btn(tr(lang, "btn_redeem"), "redeem"), btn(tr(lang, "btn_orders"), "orders")],
            [btn(tr(lang, "btn_language"), "lang_menu"), btn(tr(lang, "btn_menu"), "home")]]


def cat_buttons(cats):
    return [[btn(f"{cat_emoji(n)}  {n}", f"cat_u:{n}")] for n in cats]


def main_menu(lang="bn"):
    return InlineKeyboardMarkup([
        [btn(tr(lang, "btn_new"), "shop")],
        [btn(tr(lang, "btn_balance"), "balance"), btn(tr(lang, "btn_deposit"), "deposit")],
        [btn(tr(lang, "btn_orders"), "orders"), btn(tr(lang, "btn_redeem"), "redeem")],
        [btn(tr(lang, "btn_favs"), "favs"), btn(tr(lang, "btn_search"), "search")],
        [btn(tr(lang, "btn_language"), "lang_menu")]]
        + ([[InlineKeyboardButton("☎️ Support", url=f"https://t.me/{get_setting('support')}")]]
           if get_setting("support") else []))


def shop_menu(lang="bn"):
    """ক্যাটাগরি কম হলে সরাসরি, বেশি হলে প্ল্যাটফর্ম অনুযায়ী।"""
    cats = [c["name"] for c in list_categories()]
    if len(cats) <= PER:
        rows = cat_buttons(cats)
    else:
        found = {platform_of(n) for n in cats}
        tiles = [btn(f"{platform_emoji(p)} {p.title()}", f"pl:{p}:0") for p in PLATFORMS + ["others"] if p in found]
        rows = [tiles[i:i + 2] for i in range(0, len(tiles), 2)]
    return InlineKeyboardMarkup(rows + [[btn(tr(lang, "btn_menu"), "home")]])


def after_order_markup(oid, lang="bn"):
    """অর্ডার সফল হওয়ার পর: প্রথমে 'পুনরায় এই অর্ডারটি করুন', তারপর বিস্তারিত ও মেনু।"""
    return InlineKeyboardMarkup([
        [btn(tr(lang, "btn_again"), f"again:{oid}")],
        [btn(tr(lang, "btn_report"), f"report:{oid}"), btn(tr(lang, "btn_menu"), "home")],
    ])


def greet_name(user):
    if user.username:
        return f"@{user.username}"
    name = " ".join(p for p in (user.first_name, user.last_name) if p)
    return name.strip() or "বন্ধু"


def welcome_text(user, lang="bn"):
    row = get_user(user.id)
    bal = money(row["balance"]) if row else money(0)
    return ui.welcome_card(brand(), greet_name(user), user.id, bal,
                           user_stats(user.id)["orders"], vip_line(user.id), lang)


def cancel_kb(lang="bn"):
    return InlineKeyboardMarkup([[btn(tr(lang, "btn_cancel"), "flowcancel")]])


def voice_ask_text(lang):
    return card(tr(lang, "voice_title"), tr(lang, "voice_body"), icon="🔊", lang=lang)


def voice_markup(lang):
    return InlineKeyboardMarkup([[btn(tr(lang, "btn_voice_on"), "voice:on"),
                                  btn(tr(lang, "btn_voice_off"), "voice:off")]])


def settings_text(lang, uid):
    state = tr(lang, "voice_now_on" if voice_pref(uid) == 1 else "voice_now_off")
    return card(tr(lang, "settings_title"), f"{tr(lang, 'settings_body')}\n\n{state}", icon="⚙️", lang=lang)


def settings_markup(lang, uid):
    voice_btn = (btn(tr(lang, "btn_voice_off"), "voice:off") if voice_pref(uid) == 1
                 else btn(tr(lang, "btn_voice_on"), "voice:on"))
    return InlineKeyboardMarkup([
        [btn(tr(lang, "btn_lang_bn"), "lang:bn"), btn(tr(lang, "btn_lang_en"), "lang:en")],
        [voice_btn],
        [btn(tr(lang, "btn_menu"), "home")],
    ])


async def send_start_screens(context, chat_id, user, lang):
    """ভয়েস পছন্দ এখনো না জানা থাকলে আগে তা জিজ্ঞেস করে, নাহলে মেনু দেখায়।"""
    if voice_pref(chat_id) is None:
        await say(context, chat_id, "voice_ask", voice_ask_text(lang), voice_markup(lang))
        return
    await say(context, chat_id, "welcome", welcome_text(user, lang), main_menu(lang))


# ---------- Loading (ব্র্যান্ডেড স্পিনার + ২০ ঘরের প্রগ্রেস বার) ----------
LOAD_STAGES = ["🔐 যাচাই হচ্ছে", "📡 প্যানেলে পাঠানো হচ্ছে", "✅ নিশ্চিত হচ্ছে"]
LOAD_DONE = "✅ সম্পন্ন হয়েছে"
# (শতাংশ, ধাপের নাম): প্রথম ধাপে কাজের নাম, পরে প্যানেলের ধাপগুলো
LOAD_STEPS = [(15, 0), (45, 0), (70, 1), (90, 2), (100, 3)]


def panel_head():
    """উপরের ব্র্যান্ড লাইন: অ্যাডমিনের দেওয়া নাম, না থাকলে SMS PANEL।"""
    return f"📡 <b>{h(brand() or 'SMS PANEL')}</b>"


def loading_frames(label):
    """ব্র্যান্ড লাইন, ধাপের নাম, প্রগ্রেস বার ও শতাংশ। শেষে ✅ সম্পন্ন।"""
    frames = []
    for pct, stage in LOAD_STEPS:
        filled = round(pct / 5)
        bar = "▰" * filled + "▱" * (20 - filled)
        if stage == 0:
            text = h(label)
        elif stage == 3:
            text = LOAD_DONE
        else:
            text = LOAD_STAGES[stage]
        frames.append(f"{panel_head()}\n<b>{text}</b>\n<code>{bar}</code>  <b>{pct}%</b>")
    return frames


async def show_loading(context, chat_id, label, delay=0.2):
    """অ্যাডমিনের দেওয়া GIF/ভিডিও থাকলে সেটা, নাহলে স্পিনার + প্রগ্রেস বার।"""
    frames = loading_frames(label)
    anim = get_setting("loading_anim")
    kind = get_setting("loading_kind") or "animation"
    msg = None
    is_media = False
    if anim:
        try:
            sender = context.bot.send_video if kind == "video" else context.bot.send_animation
            msg = await sender(chat_id, anim, caption=f"⏳ {h(label)}")
            is_media = True
        except Exception as e:
            log.warning("loading animation failed: %s", e)
            msg = None
    if msg is None:
        msg = await context.bot.send_message(chat_id, frames[0])
    for f in frames[1:]:
        await asyncio.sleep(delay)
        try:
            if is_media:
                await msg.edit_caption(caption=f)
            else:
                await msg.edit_text(f)
        except BadRequest:
            pass
        except Exception as e:
            log.warning("loading frame skipped: %s", e)
            break
    return msg


async def finish_loading(msg):
    try:
        await msg.delete()
    except Exception:
        pass


async def _open_flow(context, chat_id, text):
    """লোডিং বার্তা খোলে। অ্যাডমিনের দেওয়া GIF/ভিডিও থাকলে সেটা ক্যাপশনসহ, নাহলে লেখা বার্তা।"""
    media = get_setting("loading_anim")
    if media:
        kind = get_setting("loading_kind") or "animation"
        try:
            sender = context.bot.send_video if kind == "video" else context.bot.send_animation
            return await sender(chat_id, media, caption=text), True
        except Exception as e:
            log.warning("loading animation failed: %s", e)
    return await context.bot.send_message(chat_id, text), False


async def _edit_flow(msg, text, is_media, markup=None):
    try:
        if is_media:
            await msg.edit_caption(caption=text, reply_markup=markup)
        else:
            await msg.edit_text(text, reply_markup=markup)
    except BadRequest:
        pass  # একই লেখা আবার গেলে টেলিগ্রাম "not modified" দেয়, সমস্যা নেই
    except Exception as e:
        log.warning("loading frame skipped: %s", e)


async def run_flow(context, chat_id, kind, lang, work=None, final_text=None, final_markup=None):
    """ধাপভিত্তিক লোডিং অ্যানিমেশন। work (awaitable) দেওয়া থাকলে সেটা শেষ না হওয়া পর্যন্ত
    অ্যানিমেশন চলে; কাজ আগে শেষ হলে সরাসরি সম্পন্ন ফ্রেমে যায়, ফলে ইউজারকে অপেক্ষা করতে হয় না।

    ফেরত: (বার্তা, ফলাফল, ত্রুটি)। ত্রুটি হলে ফলাফল None, আর বার্তা ⚠️ ফ্রেমে থাকে।
    final_text দিলে বার্তাটি সেই লেখায় বদলে যায়; না দিলে কলার নিজে বার্তাটি মুছবে।"""
    brand_name = brand() or None
    frames = ui.flow_frames(kind, lang, brand_name)
    msg, is_media = await _open_flow(context, chat_id, frames[0])
    task = asyncio.ensure_future(work) if work is not None else None

    for frame in frames[1:-1]:
        if task is not None and task.done():
            break
        await asyncio.sleep(ui.FRAME_DELAY)
        await _edit_flow(msg, frame, is_media)

    tick = 0
    while task is not None and not task.done():
        await asyncio.sleep(ui.FRAME_DELAY)
        tick += 1
        await _edit_flow(msg, ui.hold_frame(kind, lang, brand_name, tick), is_media)

    result, error = None, None
    if task is not None:
        try:
            result = await task
        except Exception as e:
            error = e

    if error is not None:
        await _edit_flow(msg, ui.error_frame(kind, lang, brand_name), is_media)
        return msg, None, error

    await asyncio.sleep(0.35)
    await _edit_flow(msg, frames[-1], is_media)
    if final_text is None:
        return msg, result, None
    if is_media:
        # ক্যাপশনের সীমা ছোট; তাই GIF বার্তা মুছে লেখা বার্তা পাঠানো হয়
        await finish_loading(msg)
        msg = await context.bot.send_message(chat_id, final_text, reply_markup=final_markup,
                                             link_preview_options=LinkPreviewOptions(is_disabled=True))
    else:
        await _edit_flow(msg, final_text, False, markup=final_markup)
    return msg, result, None


async def notify_user(context, uid, text):
    try:
        await context.bot.send_message(uid, text)
    except Exception as e:
        log.warning("notify %s failed: %s", uid, e)


async def notify_key(context, uid, key, **kw):
    """ইউজারের নিজের ভাষায় বিজ্ঞপ্তি পাঠায়।"""
    await notify_user(context, uid, tr(L(uid), key, **kw))


# ============================================================
# Screen sender: ছবি + লেখা + (ভয়েস চালু থাকলে) ভয়েস
# ============================================================
_photo_cache = {}  # লোকাল ডিফল্ট ছবির path -> Telegram file_id (একবার আপলোড হলেই যথেষ্ট)


async def _send_photo(context, chat_id, ref, caption, markup):
    if os.path.isfile(ref):
        if ref in _photo_cache:
            return await context.bot.send_photo(chat_id, _photo_cache[ref], caption=caption, reply_markup=markup)
        with open(ref, "rb") as f:
            msg = await context.bot.send_photo(chat_id, f, caption=caption, reply_markup=markup)
        _photo_cache[ref] = msg.photo[-1].file_id
        return msg
    return await context.bot.send_photo(chat_id, ref, caption=caption, reply_markup=markup)


async def _send_voice(context, chat_id, scopes):
    found = voice_ref(scopes)
    if not found:
        return
    kind, fid = found
    try:
        if kind == "audio":
            await context.bot.send_audio(chat_id, fid)
        else:
            await context.bot.send_voice(chat_id, fid)
    except Exception as e:
        log.warning("voice send failed (%s): %s", scopes, e)


async def say(context, chat_id, key, text, markup=None, photo=None, voice_scopes=()):
    """একটি ফিচার-স্ক্রিন পাঠায়: ছবি (অ্যাডমিনের দেওয়া, নাহলে ডিফল্ট) + লেখা।
    লেখা বড় হলে ছবি আলাদা যায় আর লেখা পরে যায়। ইউজার ভয়েস চালু রাখলে
    এই স্ক্রিনের ভয়েস বার্তাও যায়। ব্যক্তিগত চ্যাটে chat_id-ই ইউজারের আইডি।"""
    ref = photo or image_ref(key) or screen_default(key)
    short = len(text) <= 900
    sent = None
    try:
        sent = await _send_photo(context, chat_id, ref, text if short else None, markup if short else None)
    except Exception as e:
        log.warning("screen photo failed (%s): %s", key, e)
        sent = None
    if sent is None or not short:
        sent = await context.bot.send_message(chat_id, text, reply_markup=markup,
                                              link_preview_options=LinkPreviewOptions(is_disabled=True))
    if voice_pref(chat_id) == 1:
        await _send_voice(context, chat_id, (*voice_scopes, key))
    return sent


# ============================================================
# Gate: ব্যান, বাধ্যতামূলক জয়েন, ভাষা বাছাই
# ============================================================
async def gate(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.channel_post or update.edited_channel_post or update.my_chat_member:
        return  # চ্যানেলের আপডেটে ইউজার চেক লাগে না
    user = update.effective_user
    if user and not is_admin_id(user.id) and is_private() and not is_allowed_username(user.username):
        # প্রাইভেট মোড: অনুমোদিত নয় এমন কেউ কোনো উত্তর পায় না, ত্রুটি বার্তাও না
        if update.callback_query:
            try:
                await update.callback_query.answer()
            except Exception:
                pass
        raise ApplicationHandlerStop
    if updater.state["updating"] and user and not is_admin_id(user.id):
        updater.state["waiting"].add(user.id)
        text = "⏳ আপডেট হচ্ছে… একটু পরে চেষ্টা করুন।\nUpdating, please wait."
        if update.callback_query:
            await update.callback_query.answer(text, show_alert=True)
        elif update.message:
            await update.message.reply_text(text)
        raise ApplicationHandlerStop
    user = update.effective_user
    if user is None:
        return
    upsert_user(user)
    if is_admin_id(user.id):
        return
    row = get_user(user.id)
    lang = row["lang"] if row and row["lang"] else None
    ui_lang = lang or "bn"

    if row and row["is_banned"]:
        until = parse_dt(row["banned_until"])
        if until and now_dt() >= until:
            set_ban(user.id, None, 0)
        else:
            text = (tr(ui_lang, "banned_until", until=fmt_time(row["banned_until"]))
                    if until else tr(ui_lang, "banned_perm"))
            if update.callback_query:
                await update.callback_query.answer(text, show_alert=True)
            elif update.message:
                await update.message.reply_text(text)
            raise ApplicationHandlerStop

    chat_id = update.effective_chat.id if update.effective_chat else user.id
    if not await is_member(context.bot, user.id):
        if update.callback_query:
            await update.callback_query.answer(both("join_alert", " · "), show_alert=True)
        await say(context, chat_id, "join", JOIN_TEXT, join_markup())
        raise ApplicationHandlerStop

    data = update.callback_query.data if update.callback_query else ""
    if lang is None and not (data or "").startswith("lang:"):
        if update.callback_query:
            await update.callback_query.answer()
        await say(context, chat_id, "lang", LANG_TEXT, lang_markup())
        raise ApplicationHandlerStop


# ============================================================
# Commands
# ============================================================
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("flow", None)
    uid = update.effective_user.id
    chat_id = update.effective_chat.id
    lang = L(uid)
    loader = await show_loading(context, chat_id, tr(lang, "load_prep"))
    await finish_loading(loader)
    await send_start_screens(context, chat_id, update.effective_user, lang)


async def cmd_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        return
    context.user_data.pop("flow", None)
    await update.message.reply_text(**admin_home())


@admin_only
async def cmd_users_regex(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await send_users(context, update.message.chat.id)


# ============================================================
# User views
# ============================================================
def order_line(r):
    return (f"🧾 <code>{h(order_label(r))}</code>  ·  <b>{money(r['cost'])}</b>\n"
            f"└ {h(r['service_name'])} × {r['quantity']}")


def refill_text(row, lang="bn"):
    if row["refill_id"]:
        return tr(lang, "refill_done", rid=h(row["refill_id"]))
    if refill_eligible(row):
        return tr(lang, "refill_active", days=refill_days_for(row))
    return tr(lang, "refill_none")


def service_list_markup(name, lang, page):
    rows = [[btn(f"{money(x['price'])} · {x['name']}", f"svc:{x['key']}")] for x in list_services(platform=name)]
    idx = [c["name"] for c in list_categories()].index(name)
    kb = pager(rows, f"sp:{idx}:", page)
    kb.append([btn(tr(lang, "btn_back"), "shop")])
    return InlineKeyboardMarkup(kb)


async def show_category(context, chat_id, name, lang):
    srvs = list_services(platform=name)
    if not srvs:
        await context.bot.send_message(
            chat_id, card(tr(lang, "cat_empty_title"), tr(lang, "cat_empty_body", name=h(name)),
                          icon="⚠️", lang=lang),
            reply_markup=main_menu(lang))
        return
    text = card(f"{cat_emoji(name)} {name}", tr(lang, "cat_hint"), icon="📂", lang=lang)
    markup = service_list_markup(name, lang, 0)
    await say(context, chat_id, "category", text, markup, photo=category_logo(name),
              voice_scopes=(f"cat:{name}",))


async def send_qty_prompt(context, chat_id, srv, lang):
    mx = srv["max_qty"]
    if mx:
        limit = tr(lang, "qty_body_minmax", min=srv["min_qty"], max=mx)
    else:
        limit = tr(lang, "qty_body_min", min=srv["min_qty"])
    presets = [n for n in QTY_PRESETS if n >= srv["min_qty"] and (mx == 0 or n <= mx)]
    kb = [[btn(str(n), f"qty:{n}") for n in presets[i:i + 2]] for i in range(0, len(presets), 2)]
    kb.append([btn(tr(lang, "btn_cancel"), "flowcancel")])
    await say(context, chat_id, "qty",
              card(tr(lang, "qty_title"), limit, hint=tr(lang, "step2_hint"), icon="📊", lang=lang),
              InlineKeyboardMarkup(kb))


async def show_service(context, chat_id, srv, lang):
    body = tr(lang, "svc_info", price=money(srv["price"]), min=srv["min_qty"],
              max=(srv["max_qty"] or tr(lang, "unlimited")))
    text = ui.service_card(service_title(srv), money(srv["price"]), str(srv["min_qty"]),
                           str(srv["max_qty"] or tr(lang, "unlimited")), tr(lang, "step1_hint"),
                           srv["emoji"], lang)
    photo = srv["photo_id"] or (category_logo(srv["platform"]) if srv["platform"] else None)
    kb = InlineKeyboardMarkup([
        [btn(tr(lang, "fav_del" if is_fav(chat_id, srv["key"]) else "fav_add"), f"fav:{srv['key']}")],
        *cancel_kb(lang).inline_keyboard])
    await say(context, chat_id, "service", text, kb, photo=photo,
              voice_scopes=(f"svc:{srv['key']}",))


async def start_order_flow(context, chat_id, uid, srv, lang):
    if get_setting("shop_off") == "1":
        await context.bot.send_message(chat_id, "🔴 নতুন অর্ডার সাময়িক বন্ধ আছে।\nNew orders are paused for now.")
        return
    if not srv or not srv["active"]:
        context.user_data.pop("flow", None)
        await context.bot.send_message(
            chat_id, card(tr(lang, "svc_gone_title"), tr(lang, "svc_gone_body"), icon="⚠️", lang=lang),
            reply_markup=main_menu(lang))
        return
    context.user_data["flow"] = {"name": "order", "step": "link", "data": {"key": srv["key"]}}
    await show_service(context, chat_id, srv, lang)


async def set_qty_summary(context, chat_id, flow, qty, uid, lang):
    d = flow["data"]
    srv = get_service(d["key"])
    if not srv or not srv["active"]:
        context.user_data.pop("flow", None)
        await context.bot.send_message(
            chat_id, card(tr(lang, "svc_gone_title"), tr(lang, "svc_gone_body"), icon="⚠️", lang=lang),
            reply_markup=main_menu(lang))
        return
    if qty < srv["min_qty"] or (srv["max_qty"] and qty > srv["max_qty"]):
        msg = (tr(lang, "qty_range", min=srv["min_qty"], max=srv["max_qty"]) if srv["max_qty"]
               else tr(lang, "qty_range_min", min=srv["min_qty"]))
        await context.bot.send_message(chat_id, msg)
        return
    d["qty"] = qty
    d.pop("runs", None)
    if srv["dripfeed"] and (not srv["max_qty"] or qty * 2 <= srv["max_qty"]):
        flow["step"] = "mode"
        await context.bot.send_message(chat_id, tr(lang, "drip_ask"), reply_markup=InlineKeyboardMarkup([
            [btn(tr(lang, "btn_normal"), "dm:normal"), btn("💧 Drip-feed", "dm:drip")],
            [btn(tr(lang, "btn_cancel"), "flowcancel")]]))
        return
    await send_summary(context, chat_id, flow, uid, lang)


async def ask_drip(context, chat_id, flow, step, lang):
    flow["step"] = step
    presets = (2, 5, 10, 24) if step == "runs" else (5, 15, 30, 60)
    await context.bot.send_message(chat_id, tr(lang, f"drip_{step}"), reply_markup=InlineKeyboardMarkup([
        [btn(str(n), f"dv:{step}:{n}") for n in presets], [btn(tr(lang, "btn_cancel"), "flowcancel")]]))


async def drip_value(context, chat_id, flow, value, uid, lang):
    d = flow["data"]
    srv = get_service(d["key"])
    if flow["step"] == "runs":
        top = min(1000, srv["max_qty"] // d["qty"]) if srv["max_qty"] else 1000
        if not 2 <= value <= top:
            await context.bot.send_message(chat_id, tr(lang, "drip_range", min=2, max=top))
            return
        d["runs"] = value
        await ask_drip(context, chat_id, flow, "interval", lang)
    else:
        if not 1 <= value <= 1440:
            await context.bot.send_message(chat_id, tr(lang, "drip_range", min=1, max=1440))
            return
        d["interval"] = value
        await send_summary(context, chat_id, flow, uid, lang)


async def send_summary(context, chat_id, flow, uid, lang):
    d = flow["data"]
    srv = get_service(d["key"])
    qty, runs = d["qty"], d.get("runs")
    total = qty * (runs or 1)
    cost = round(total * srv["price"] / 1000, 4)
    d.update(cost=cost, total=total)
    flow["step"] = "confirm"
    balance = get_user(uid)["balance"]
    after = balance - cost
    warn = "" if balance >= cost else tr(lang, "low_balance_note")
    body = tr(lang, "summary_body", cat=h(srv["platform"] or "—"), svc=h(srv["name"]), link=h(d["link"]),
              qty=qty, cost=money(cost), bal=money(balance),
              after=money(after) if after >= 0 else "—")
    if runs:
        body += "\n" + tr(lang, "drip_info", runs=runs, every=d["interval"], total=total)
    text = card(tr(lang, "summary_title"), body, hint=tr(lang, "step3_hint"), icon="📋", lang=lang) + warn
    kb = InlineKeyboardMarkup([
        [btn(tr(lang, "btn_confirm"), "order_confirm"), btn(tr(lang, "btn_decline"), "order_cancel")],
    ] + ([[copy_btn(tr(lang, "btn_copy_link"), d["link"])]] if len(d["link"]) <= 256 else []))
    await say(context, chat_id, "summary", text, kb)


_order_locks = {}


def _lock_for(uid):
    if uid not in _order_locks:
        _order_locks[uid] = asyncio.Lock()
    return _order_locks[uid]


async def strip_order_buttons(q):
    """সারাংশ কার্ডের 'নিশ্চিত করুন' ও 'বাতিল' বাটন সরায়।
    লেখা ও 'লিংক কপি' বাটন যেমন আছে তেমনই থাকে। ফলে একই বাটন দুইবার চাপার সুযোগ থাকে না।"""
    try:
        markup = q.message.reply_markup
        rows = []
        for row in (markup.inline_keyboard if markup else []):
            if any(getattr(b, "callback_data", None) in ("order_confirm", "order_cancel") for b in row):
                continue
            rows.append(row)
        await q.edit_message_reply_markup(reply_markup=InlineKeyboardMarkup(rows) if rows else None)
    except BadRequest:
        pass
    except Exception as e:
        log.warning("strip order buttons failed: %s", e)


async def place_order(q, context, flow):
    if get_setting("shop_off") == "1":
        await context.bot.send_message(q.message.chat.id, "🔴 নতুন অর্ডার সাময়িক বন্ধ আছে।\nNew orders are paused for now.")
        return
    d = flow["data"]
    context.user_data.pop("flow", None)
    uid = q.from_user.id
    chat_id = q.message.chat.id
    lang = L(uid)
    srv = get_service(d["key"])
    if not srv or not srv["active"]:
        await context.bot.send_message(
            chat_id, card(tr(lang, "svc_gone_title"), tr(lang, "svc_gone_body"), icon="⚠️", lang=lang),
            reply_markup=main_menu(lang))
        return
    if not charge_order(uid, d["cost"]):
        await context.bot.send_message(
            chat_id, card(tr(lang, "low_balance_title"), tr(lang, "low_balance_body"), icon="❌", lang=lang),
            reply_markup=main_menu(lang))
        return

    params = {"action": "add", "service": str(srv["panel_id"]), "link": d["link"], "quantity": d["qty"]}
    if d.get("runs"):
        params.update(runs=d["runs"], interval=d["interval"])

    async def call_panel():
        try:
            return await panel(params)
        except httpx.HTTPError as e:
            return {"error": str(e)}

    loader, resp, err = await run_flow(context, chat_id, "order", lang, work=call_panel())
    if err is not None:
        resp = {"error": str(err)}  # অপ্রত্যাশিত ত্রুটিও ব্যর্থ অর্ডারের পথে গিয়ে টাকা ফেরত পায়

    if "order" not in resp:
        adjust_balance(uid, d["cost"], "refund", "ব্যর্থ অর্ডার ফেরত")
        log.error("panel add failed: %s", resp)
        await notify_user(context, ADMIN_ID,
                          card("প্যানেল অর্ডার ব্যর্থ", f"ইউজার: <code>{uid}</code>\nসার্ভিস: {h(service_title(srv))}\n"
                               f"কারণ: {h(resp)}", icon="⚠️"))
        await finish_loading(loader)
        await context.bot.send_message(
            chat_id, card(tr(lang, "order_fail_title"), tr(lang, "order_fail_body"), icon="❌", lang=lang),
            reply_markup=main_menu(lang))
        return

    panel_id = str(resp["order"])
    try:
        oid, label = save_order(uid, srv, d["link"], d["total"], d["cost"], panel_id)
        if d.get("runs"):
            with closing(db()) as c:
                c.execute("UPDATE orders SET runs=?, interval_min=? WHERE id=?", (d["runs"], d["interval"], oid))
    except Exception:
        log.exception("save_order failed after panel order %s", panel_id)
        await finish_loading(loader)
        await notify_user(context, ADMIN_ID, card("অর্ডার সেভ হয়নি",
                          f"প্যানেল অর্ডার: <code>{h(panel_id)}</code>\nইউজার: <code>{uid}</code>", icon="⚠️"))
        await context.bot.send_message(
            chat_id, card(tr(lang, "order_saved_title"), tr(lang, "order_saved_body"), icon="✅", lang=lang),
            reply_markup=main_menu(lang))
        return

    await finish_loading(loader)
    bal = get_user(uid)["balance"]
    success = ui.order_success_card(label, srv["platform"], srv["name"], d["total"], money(d["cost"]),
                                    money(bal), now_str(), lang)
    try:
        await say(context, chat_id, "success", success, after_order_markup(oid, lang))
    except Exception:
        log.exception("success message failed (order %s)", label)

    try:
        user = get_user(uid)
        await post_order_channels(context, label, user, srv, d["link"], d["total"], d["cost"], panel_id)
    except Exception:
        log.exception("channel posting failed (order %s)", label)


def redeem_message(status, amount, lang):
    if status == "ok":
        return card(tr(lang, "redeem_ok_title"), tr(lang, "redeem_ok_body", amt=money(amount)), icon="🎉", lang=lang)
    if status == "already":
        return card(tr(lang, "redeem_used_title"), tr(lang, "redeem_used_body"), icon="⚠️", lang=lang)
    if status == "expired":
        return card(tr(lang, "redeem_expired_title"), tr(lang, "redeem_expired_body"), icon="⌛", lang=lang)
    return card(tr(lang, "redeem_bad_title"), tr(lang, "redeem_bad_body"), icon="❌", lang=lang)


async def do_redeem(context, chat_id, uid, code):
    lang = L(uid)
    loader = await show_loading(context, chat_id, tr(lang, "load_code"))
    status, amount = redeem(uid, code)
    await finish_loading(loader)
    await say(context, chat_id, "redeem", redeem_message(status, amount, lang), main_menu(lang))


async def send_report(context, chat_id, row, lang):
    body = tr(lang, "report_body", svc=h(row["service_name"]), qty=row["quantity"],
              cost=money(row["cost"]), time=h(fmt_time(row["created"])), refill=refill_text(row, lang))
    if refill_eligible(row):
        deadline = refill_deadline(row)
        body += "\n" + tr(lang, "refill_timer", date=deadline.strftime("%d %b %Y, %I:%M %p"))
    text = card(tr(lang, "report_title", no=order_label(row)), body, icon="📝", lang=lang)
    rows = []
    if refill_eligible(row):
        rows.append([btn(tr(lang, "btn_refill"), f"refill:{row['id']}")])
    rows.insert(0, [btn(tr(lang, "btn_live"), f"live:{row['id']}")])
    rows.append([btn(tr(lang, "btn_menu"), "home")])
    await say(context, chat_id, "report", text, InlineKeyboardMarkup(rows))


async def do_refill(context, chat_id, uid, oid):
    lang = L(uid)
    row = get_order(oid)
    if not row or row["user_id"] != uid:
        await context.bot.send_message(
            chat_id, card(tr(lang, "order_forbidden_title"), tr(lang, "order_forbidden_body"), icon="⚠️", lang=lang),
            reply_markup=main_menu(lang))
        return
    if not refill_eligible(row):
        await context.bot.send_message(
            chat_id, card(tr(lang, "refill_unavailable_title"), tr(lang, "refill_unavailable_body"),
                          icon="⚠️", lang=lang),
            reply_markup=main_menu(lang))
        return
    loader = await show_loading(context, chat_id, tr(lang, "load_refill"))
    try:
        resp = await panel({"action": "refill", "order": row["panel_order"]})
    except httpx.HTTPError as e:
        resp = {"error": str(e)}
    await finish_loading(loader)
    if "refill" in resp:
        set_refill(oid, str(resp["refill"]))
        await say(context, chat_id, "refill",
                  card(tr(lang, "refill_ok_title"),
                       tr(lang, "refill_ok_body", no=h(order_label(row)), rid=h(resp["refill"])),
                       icon="✅", lang=lang),
                  main_menu(lang))
    else:
        log.error("refill failed: %s", resp)
        await context.bot.send_message(
            chat_id, card(tr(lang, "refill_fail_title"), tr(lang, "refill_fail_body"), icon="❌", lang=lang),
            reply_markup=main_menu(lang))


async def send_orders_list(context, chat_id, uid, lang):
    rows = user_orders(uid)
    if not rows:
        await say(context, chat_id, "orders",
                  card(tr(lang, "orders_title"), tr(lang, "orders_empty"), icon="📦", lang=lang),
                  main_menu(lang))
        return
    body = "\n".join(ui.order_row(order_label(r), ui.order_state(r["final"] or r["status"], lang),
                                  r["service_name"], r["quantity"], money(r["cost"])) for r in rows)
    kb = [[btn(f"📝 {order_label(r)}", f"report:{r['id']}")] for r in rows[:5]]
    kb.append([btn(tr(lang, "btn_menu"), "home")])
    await say(context, chat_id, "orders", card(tr(lang, "orders_title"), body, icon="📦", lang=lang),
              InlineKeyboardMarkup(kb))


def balance_text(uid, lang):
    row = get_user(uid)
    st = user_stats(uid)
    return ui.balance_card(money(row["balance"]), money(st["deposits"]), money(st["spent"]),
                           money(st["redeems"]), st["orders"], vip_line(uid), lang)


def deposit_text(uid, lang):
    sup = support_username()
    contact = tr(lang, "contact_support", sup=h(sup)) if sup else tr(lang, "contact_none")
    return ui.deposit_card(contact, uid, lang)


# ============================================================
# Callbacks (ইউজার)
# ============================================================
async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    try:
        await q.answer()
    except BadRequest:
        pass
    chat_id = q.message.chat.id
    lang = L(q.from_user.id)
    loader = None
    try:
        await route_callback(q, context, chat_id)
    except Exception as e:
        log.exception("callback failed")
        await context.bot.send_message(chat_id, card(tr(lang, "err_title"), tr(lang, "err_body"), icon="⚠️", lang=lang),
                                       reply_markup=main_menu(lang))
        await notify_user(context, ADMIN_ID, card("ত্রুটি ধরা পড়েছে",
                          f"<code>{h(type(e).__name__)}: {h(str(e))[:300]}</code>\nবাটন: <code>{h(data_of(q))}</code>",
                          icon="🐞"))
    finally:
        await finish_loading(loader)


async def route_callback(q, context, chat_id):
    data = q.data or ""
    uid = q.from_user.id
    lang = L(uid)
    flow = context.user_data.get("flow")

    if data in ("home", "joincheck"):
        context.user_data.pop("flow", None)
        await say(context, chat_id, "home", welcome_text(q.from_user, lang), main_menu(lang))

    elif data.startswith("lang:"):
        code = data.split(":", 1)[1]
        if code not in ("bn", "en"):
            return
        set_lang(uid, code)
        lang = code
        await send_start_screens(context, chat_id, q.from_user, lang)

    elif data.startswith("voice:"):
        set_voice_pref(chat_id, data.endswith(":on"))
        await say(context, chat_id, "welcome", welcome_text(q.from_user, lang), main_menu(lang))

    elif data == "lang_menu":
        await say(context, chat_id, "settings", settings_text(lang, uid), settings_markup(lang, uid))

    elif data.startswith("fav:"):
        srv = get_service(data[4:])
        if srv:
            on = toggle_fav(uid, srv["key"])
            await context.bot.send_message(chat_id, tr(lang, "fav_on" if on else "fav_off"))
    elif data == "favs":
        context.user_data.pop("flow", None)
        keys, cats = fav_keys(uid), {c["name"] for c in list_categories()}
        kb = [[btn(f"⭐ {money(s['price'])} · {s['name']}", f"svc:{s['key']}")]
              for s in list_services() if s["key"] in keys and s["platform"] in cats][:30]
        await context.bot.send_message(chat_id, tr(lang, "favs_head" if kb else "favs_empty"),
                                       reply_markup=InlineKeyboardMarkup(kb + [[btn(tr(lang, "btn_menu"), "home")]]))
    elif data == "shop":
        context.user_data.pop("flow", None)
        await context.bot.send_message(chat_id, card(tr(lang, "btn_new"), tr(lang, "shop_body"), icon="🛒", lang=lang),
                                       reply_markup=shop_menu(lang))
    elif data == "search":
        context.user_data["flow"] = {"name": "search", "step": "text", "data": {}}
        await context.bot.send_message(chat_id, tr(lang, "search_ask"), reply_markup=cancel_kb(lang))
    elif data.startswith("live:"):
        row = get_order(int(data[5:]))
        if row and row["user_id"] == uid:
            try:
                r = await panel({"action": "status", "order": row["panel_order"]})
            except httpx.HTTPError:
                r = {}
            if "status" in r:
                st, bar = status_view(r["status"], r.get("remains"), row["quantity"], lang)
                msg = tr(lang, "live_body", no=h(order_label(row)), st=h(st), bar=bar,
                         start=h(r.get("start_count") or "—"), left=h(r.get("remains") or "0"))
            else:
                msg = tr(lang, "live_fail")
            await context.bot.send_message(chat_id, msg, reply_markup=InlineKeyboardMarkup([
                [btn(tr(lang, "btn_live"), data), btn(tr(lang, "btn_menu"), "home")]]))
    elif data.startswith("rel:ack"):
        parts = data.split(":")
        rel = get_release(int(parts[2])) if len(parts) > 2 and parts[2].isdigit() else latest_release()
        if not rel:
            await say(context, chat_id, "home", card(tr(lang, "rel_title"), tr(lang, "rel_none"), icon="🆕", lang=lang),
                      main_menu(lang))
        else:
            await run_flow(context, chat_id, "release", lang,
                           final_text=release_text(rel, lang), final_markup=main_menu(lang))
    elif data == "noop":
        return
    elif data.startswith("pl:"):
        _, plat, page = data.split(":")
        cats = [c["name"] for c in list_categories() if platform_of(c["name"]) == plat]
        kb = pager(cat_buttons(cats), f"pl:{plat}:", int(page)) + [[btn(tr(lang, "btn_back"), "shop")]]
        try:
            await q.edit_message_reply_markup(InlineKeyboardMarkup(kb))
        except BadRequest:
            pass
    elif data.startswith("sp:"):
        _, idx, page = data.split(":")
        cats = list_categories()
        if int(idx) < len(cats):
            try:
                await q.edit_message_reply_markup(service_list_markup(cats[int(idx)]["name"], lang, int(page)))
            except BadRequest:
                pass
    elif data.startswith(("dm:", "dv:")):
        parts = data.split(":")
        want = ("mode",) if parts[0] == "dm" else (parts[1],)
        if not flow or flow["name"] != "order" or flow["step"] not in want:
            return
        if parts[0] == "dv":
            await drip_value(context, chat_id, flow, int(parts[2]), uid, lang)
        elif parts[1] == "drip":
            await ask_drip(context, chat_id, flow, "runs", lang)
        else:
            await send_summary(context, chat_id, flow, uid, lang)

    elif data.startswith("cat_u:"):
        await show_category(context, chat_id, data.split(":", 1)[1], lang)

    elif data == "balance":
        await say(context, chat_id, "balance", balance_text(uid, lang), main_menu(lang))

    elif data == "deposit":
        sup = support_username()
        rows = [[copy_btn(tr(lang, "btn_copy_id"), uid)]]
        if sup:
            rows.insert(0, [copy_btn(tr(lang, "btn_copy_support"), f"@{sup}")])
            rows.append([InlineKeyboardButton(tr(lang, "btn_support"), url=f"https://t.me/{sup}")])
        rows.append([btn(tr(lang, "btn_menu"), "home")])
        await say(context, chat_id, "deposit", deposit_text(uid, lang), InlineKeyboardMarkup(rows))

    elif data == "orders":
        await send_orders_list(context, chat_id, uid, lang)

    elif data == "redeem":
        context.user_data["flow"] = {"name": "redeem", "step": "code", "data": {}}
        await say(context, chat_id, "redeem",
                  card(tr(lang, "redeem_title"), tr(lang, "redeem_prompt"), icon="🎁", lang=lang),
                  cancel_kb(lang))

    elif data.startswith("svc:"):
        srv = get_service(data.split(":", 1)[1])
        await start_order_flow(context, chat_id, uid, srv, lang)

    elif data.startswith("again:"):
        row = get_order(int(data.split(":", 1)[1]))
        if not row or row["user_id"] != uid:
            await context.bot.send_message(
                chat_id, card(tr(lang, "order_forbidden_title"), tr(lang, "order_forbidden_body"), icon="⚠️", lang=lang),
                reply_markup=main_menu(lang))
            return
        srv = get_service(row["service_key"]) if row["service_key"] else None
        await start_order_flow(context, chat_id, uid, srv, lang)

    elif data.startswith("report:"):
        row = get_order(int(data.split(":", 1)[1]))
        if not row or row["user_id"] != uid:
            await context.bot.send_message(
                chat_id, card(tr(lang, "order_forbidden_title"), tr(lang, "order_forbidden_body"), icon="⚠️", lang=lang),
                reply_markup=main_menu(lang))
            return
        await send_report(context, chat_id, row, lang)

    elif data.startswith("refill:"):
        await do_refill(context, chat_id, uid, int(data.split(":", 1)[1]))

    elif data.startswith("qty:"):
        if flow and flow["name"] == "order" and flow["step"] == "qty":
            await set_qty_summary(context, chat_id, flow, int(data.split(":", 1)[1]), uid, lang)
        else:
            await context.bot.send_message(
                chat_id, card(tr(lang, "choose_first_title"), tr(lang, "choose_first_body"), icon="⚠️", lang=lang),
                reply_markup=main_menu(lang))

    elif data == "order_confirm":
        await strip_order_buttons(q)  # বাটন প্রথমেই সরবে, তাই দ্বিতীয়বার চাপার সুযোগ নেই
        async with _lock_for(uid):
            flow = context.user_data.get("flow")  # লক পাওয়ার পর আবার যাচাই
            if flow and flow["name"] == "order" and flow["step"] == "confirm":
                await place_order(q, context, flow)
            else:
                await context.bot.send_message(
                    chat_id, card(tr(lang, "stale_title"), tr(lang, "stale_body"), icon="⚠️", lang=lang),
                    reply_markup=main_menu(lang))

    elif data in ("order_cancel", "flowcancel"):
        if data == "order_cancel":
            await strip_order_buttons(q)
        context.user_data.pop("flow", None)
        await context.bot.send_message(
            chat_id, card(tr(lang, "cancelled_title"), tr(lang, "cancelled_body"), icon="❌", lang=lang),
            reply_markup=main_menu(lang))

    elif data.startswith(ADMIN_PREFIXES) or data in ("ban_perm_yes", "ban_perm_no"):
        if not is_admin_id(uid):
            return
        await admin_route(q, context, data, chat_id)


# ============================================================
# Admin panel (বাংলা)
# ============================================================
def admin_home():
    users, orders, spent, today = admin_stats()
    off = get_setting("shop_off") == "1"
    return {
        "text": ui.admin_home_card(not off, users, orders, today, money(spent), len(list_services())),
        "parse_mode": ParseMode.HTML,
        "reply_markup": InlineKeyboardMarkup([
            [btn("📊 সেলস রিপোর্ট", "adm:report"), btn("📢 ব্রডকাস্ট", "adm:cast")],
            [btn("🛍 সার্ভিস", "adm:m:services"), btn("📥 প্যানেল আপলোড", "adm:import")],
            [btn("👥 ইউজার", "adm:m:users"), btn("💰 ব্যালেন্স", "adm:m:money")],
            [btn("📣 চ্যানেল", "adm:m:channels"), btn("🔎 খোঁজ", "adm:m:search")],
            [btn("⚙️ সেটিং", "adm:m:settings"), btn("☎️ সাপোর্ট", "adm:support")],
            [btn("🟢 অর্ডার চালু করুন" if off else "🔴 অর্ডার বন্ধ করুন", "adm:shop")],
            [btn("🔐 অ্যাক্সেস ও প্রাইভেট মোড", "adm:m:access"), btn("👁 অটো ভিউ", "adm:av")],
            [btn("🚀 বট আপডেট", "adm:update"), btn("✖ বন্ধ করুন", "adm:close")],
        ]),
    }


def sales_report():
    out = []
    with closing(db()) as c:
        for label, days in (("📅 আজ", 0), ("🗓 ৭ দিন", 6), ("📆 ৩০ দিন", 29)):
            since = (now_dt() - timedelta(days=days)).date().isoformat()
            n, total, users = c.execute("SELECT COUNT(*), COALESCE(SUM(cost),0), COUNT(DISTINCT user_id) FROM orders "
                                        "WHERE status='placed' AND created >= ?", (since,)).fetchone()
            out.append(f"{label} ┊ <b>{money(total)}</b> · {n} অর্ডার · {users} ক্রেতা")
        top = c.execute("SELECT service_name, COUNT(*) n, SUM(cost) t FROM orders WHERE status='placed' AND created >= ? "
                        "GROUP BY service_name ORDER BY t DESC LIMIT 5", (since,)).fetchall()
    out += [DIV, "🏆 <b>সেরা সার্ভিস (৩০ দিন)</b>"]
    out += [f"{i}. {h(r['service_name'][:50])} — {money(r['t'])} ({r['n']})" for i, r in enumerate(top, 1)] or ["—"]
    return "\n".join(out)


async def broadcast(bot, text):
    ids = audience_ids()
    ok = 0
    for uid in ids:
        try:
            await bot.send_message(uid, text, parse_mode=ParseMode.HTML)
            ok += 1
        except Exception as e:
            log.info("broadcast skip %s: %s", uid, e)
        await asyncio.sleep(0.06)
    await bot.send_message(ADMIN_ID, f"📢 ব্রডকাস্ট শেষ: <b>{ok}/{len(ids)}</b> জনের কাছে গেছে।")


async def flow_adm_cast(update, context, flow):
    context.user_data.pop("flow", None)
    context.user_data["cast"] = update.message.text_html
    await update.message.reply_text("👀 <b>প্রিভিউ:</b>")
    await update.message.reply_text(update.message.text_html, reply_markup=InlineKeyboardMarkup([
        [btn("✅ সবাইকে পাঠান", "adm:castgo"), btn("✖ বাতিল", "flowcancel")]]))


async def flow_adm_support(update, context, flow):
    name = update.message.text.strip().lstrip("@")
    if not re.fullmatch(r"[A-Za-z0-9_]{5,32}", name):
        await update.message.reply_text("⚠️ সঠিক ইউজারনেম লিখুন, যেমন @myhelp", reply_markup=cancel_kb())
        return
    set_setting("support", name)
    context.user_data.pop("flow", None)
    await update.message.reply_text("✅ সাপোর্ট বাটন চালু হয়েছে।", reply_markup=admin_home()["reply_markup"])


def channels_text():
    def show(v):
        return f"<code>{h(v)}</code>" if v else "বন্ধ"
    body = (
        f"📢 চ্যানেল ১ (সকল ইউজার): {show(channel_setting('public'))}\n"
        f"🔒 চ্যানেল ২ (শুধু অ্যাডমিন): {show(channel_setting('detail'))}\n"
        f"🔐 বাধ্যতামূলক জয়েন: {show(join_channel())}"
    )
    return card("চ্যানেল সেটিং", body, hint="বন্ধ করতে চ্যানেল পাঠানোর সময় <code>off</code> লিখুন।", icon="📣")


def order_settings_text():
    mode = "বট নম্বর" if order_mode() == "bot" else "প্যানেল নম্বর"
    example = make_display_no(1, 0) if order_mode() == "bot" else "14759 (প্যানেলের আইডি)"
    body = (
        f"মোড: {mode}\n"
        f"প্রিফিক্স: {h(', '.join(order_prefixes()))}\n"
        f"উদাহরণ: <code>{h(example)}</code>"
    )
    return card("অর্ডার নম্বর", body, hint="বট নম্বর = প্রিফিক্স + ক্রমিক নম্বর। প্যানেল নম্বর = ওয়েবসাইটের নম্বর।",
                icon="🔢")


def admin_section(section):
    back = [btn("‹ ফিরে যান", "adm:m:home")]
    if section == "users":
        return (card("ইউজার ব্যবস্থাপনা", "ইউজার তালিকা, তথ্য, ব্যান ও আনব্যান।", icon="👥"),
                InlineKeyboardMarkup([
                    [btn("👥 ইউজার তালিকা", "adm:users"), btn("👤 ইউজার তথ্য", "adm:userinfo")],
                    [btn("🚫 ব্যান", "adm:ban"), btn("✅ আনব্যান", "adm:unban")],
                    [btn("✉️ ব্যক্তিগত মেসেজ", "adm:dm")],
                    back]))
    if section == "money":
        return (card("ব্যালেন্স ও রিডিম কোড", "টাকা যোগ/কাটা এবং রিডিম কোড ব্যবস্থাপনা।", icon="💰"),
                InlineKeyboardMarkup([
                    [btn("➕ ব্যালেন্স যোগ", "adm:addbal"), btn("➖ ব্যালেন্স কাটা", "adm:subbal")],
                    [btn("🎁 নতুন রিডিম কোড", "adm:codenew"), btn("🗂 কোড তালিকা", "adm:codes")],
                    [btn("⛔ কোড বন্ধ", "adm:codedel")],
                    back]))
    if section == "services":
        return (card("সার্ভিস ও ক্যাটাগরি", "ক্যাটাগরি যোগ করলে লোগো ও রিফিল সেটিং নিজে হবে।", icon="🛍"),
                InlineKeyboardMarkup([
                    [btn("➕ নতুন ক্যাটাগরি", "adm:newcat"), btn("🗂 ক্যাটাগরি তালিকা", "adm:cats")],
                    [btn("📋 সব সার্ভিস", "adm:svclist"), btn("💰 প্রাইস বদল", "adm:svcprice")],
                    [btn("🖼 সার্ভিসের ছবি", "adm:svcphoto"), btn("🗑 সার্ভিস বন্ধ", "adm:svcdel")],
                    [btn("🎙 সার্ভিসের ভয়েস", "adm:svcvoice")],
                    [btn("📥 প্যানেল থেকে আপলোড", "adm:import")],
                    [btn("💰 আইডি দিয়ে দাম বদল", "adm:bulkprice"), btn("💧 ড্রিপ-ফিড", "adm:drip")],
                    back]))
    if section == "channels":
        return (channels_text(),
                InlineKeyboardMarkup([
                    [btn("📢 চ্যানেল ১", "chset:public"), btn("🔒 চ্যানেল ২", "chset:detail")],
                    [btn("🔐 জয়েন চ্যানেল", "adm:join")],
                    [btn("🧪 চ্যানেল পরীক্ষা", "adm:chtest")],
                    back]))
    if section == "settings":
        return (card("সাধারণ সেটিং", "ব্র্যান্ড, সাপোর্ট, অর্ডার নম্বর ও লোডিং অ্যানিমেশন।", icon="⚙️"),
                InlineKeyboardMarkup([
                    [btn("🏷 ব্র্যান্ড নাম", "gen:brand"), btn("👤 সাপোর্ট", "gen:support")],
                    [btn("🔢 অর্ডার নম্বর", "adm:ordset"), btn("🎞 লোডিং GIF", "adm:loadanim")],
                    [btn("🖼 স্ক্রিন ছবি ও ভয়েস", "adm:m:media")],
                    back]))
    if section == "media":
        rows = [[btn(lbl, f"scr:{k}") for k, lbl in SCREENS[i:i + 2]] for i in range(0, len(SCREENS), 2)]
        rows.append([btn("‹ সেটিং", "adm:m:settings")])
        return (card("স্ক্রিন ছবি ও ভয়েস",
                     "প্রতিটি স্ক্রিনের জন্য আলাদা ছবি ও ভয়েস দিতে পারবেন। ছবি না দিলে ডিফল্ট ব্র্যান্ড ছবি যাবে।",
                     icon="🖼"), InlineKeyboardMarkup(rows))
    if section == "access":
        names = allowed_list()
        state = "🔒 চালু" if is_private() else "🔓 বন্ধ (সবাই ব্যবহার করতে পারবে)"
        body = (f"প্রাইভেট মোড: <b>{state}</b>\n"
                f"অনুমোদিত ইউজারনেম: <b>{len(names)}</b> জন\n\n"
                "প্রাইভেট মোড চালু থাকলে শুধু তালিকার ইউজাররা বট ব্যবহার করতে পারবে। "
                "ইউজারনেম না থাকলে বা তালিকায় না থাকলে কোনো উত্তর যাবে না।")
        return (card("অ্যাক্সেস ব্যবস্থাপনা", body, icon="🔐"),
                InlineKeyboardMarkup([
                    [btn("🔁 প্রাইভেট মোড " + ("বন্ধ করুন" if is_private() else "চালু করুন"), "adm:priv")],
                    [btn("➕ ইউজারনেম যোগ", "adm:allowadd"), btn("➖ ইউজারনেম সরান", "adm:allowdel")],
                    [btn("📋 অনুমোদিত তালিকা", "adm:allowlist")],
                    back]))
    if section == "search":
        return (card("খোঁজ ও প্যানেল", "অর্ডার খুঁজুন বা প্যানেলের ব্যালেন্স দেখুন।", icon="🔎"),
                InlineKeyboardMarkup([
                    [btn("🔎 অর্ডার খুঁজুন", "adm:orderfind"), btn("🏦 প্যানেল ব্যালেন্স", "adm:panelbal")],
                    back]))
    return None


async def admin_show(q, context, text, markup):
    try:
        await q.edit_message_text(text, reply_markup=markup, parse_mode=ParseMode.HTML)
    except BadRequest:
        await context.bot.send_message(q.message.chat.id, text, reply_markup=markup)


async def ask_svc_emoji(context, chat_id, cat):
    """সার্ভিসের ইমোজি পিকার: অ্যাডমিন একটি ইমোজি বেছে নেয়।"""
    kb, row = [], []
    for i, e in enumerate(EMOJI_CHOICES):
        row.append(btn(e, f"svcemo:{i}"))
        if len(row) == 6:
            kb.append(row)
            row = []
    if row:
        kb.append(row)
    kb.append([btn(f"↺ ডিফল্ট {cat_emoji(cat)}", "svcemo:default")])
    kb.append([btn("✖ বাতিল", "flowcancel")])
    await context.bot.send_message(
        chat_id,
        card("সার্ভিসের ইমোজি", "একটি ইমোজি বেছে নিন। এটি সার্ভিসের পাশে ইউজারের কাছে দেখাবে।", icon="🎨"),
        reply_markup=InlineKeyboardMarkup(kb))


async def admin_route(q, context, data, chat_id):
    if data == "adm:av" or data.startswith("adm:av:"):
        await autoview_route(q, context, data, chat_id)
        return
    if data == "adm:import" or data.startswith("imp:"):
        await import_route(q, context, data, chat_id)
        return
    if data in ("adm:report", "adm:shop"):
        if data == "adm:shop":
            set_setting("shop_off", "0" if get_setting("shop_off") == "1" else "1")
            view = admin_home()
            await context.bot.send_message(chat_id, view["text"], reply_markup=view["reply_markup"])
        else:
            await context.bot.send_message(chat_id, card("সেলস রিপোর্ট", sales_report(), icon="📊"),
                                           reply_markup=InlineKeyboardMarkup([[btn("‹ ফিরে যান", "adm:m:home")]]))
        return
    if data in ("adm:cast", "adm:support"):
        context.user_data["flow"] = {"name": "adm_" + data[4:], "step": "text", "data": {}}
        ask = "📢 সবাইকে যে মেসেজ পাঠাবেন তা লিখুন।" if data == "adm:cast" else "☎️ সাপোর্টের টেলিগ্রাম ইউজারনেম লিখুন।"
        await context.bot.send_message(chat_id, ask, reply_markup=cancel_kb())
        return
    if data == "adm:castgo":
        text = context.user_data.pop("cast", None)
        if text:
            await context.bot.send_message(chat_id, "⏳ পাঠানো হচ্ছে…")
            context.application.create_task(broadcast(context.bot, text))
        return
    if data == "adm:priv":
        set_private(not is_private())
        sec = admin_section("access")
        await admin_show(q, context, sec[0], sec[1])
        return
    if data in ("adm:allowadd", "adm:allowdel"):
        mode = "add" if data == "adm:allowadd" else "del"
        context.user_data["flow"] = {"name": "adm_allow", "step": "names", "data": {"mode": mode}}
        if mode == "add":
            text = card("ইউজারনেম অনুমোদন", "ইউজারনেম লিখুন। একাধিক হলে স্পেস বা কমা দিয়ে লিখুন।\n"
                        "উদাহরণ: <code>@rahim, karim_01</code>", icon="➕")
        else:
            text = card("ইউজারনেম সরান", "যে ইউজারনেমের অনুমতি সরাবেন তা লিখুন।\n"
                        "উদাহরণ: <code>@rahim</code>", icon="➖")
        await context.bot.send_message(chat_id, text, reply_markup=cancel_kb())
        return
    if data == "adm:allowlist":
        names = allowed_list()
        shown = "\n".join(f"• @{h(n)}" for n in names[:150]) or "এখনো কেউ নেই।"
        if len(names) > 150:
            shown += f"\n… আরও {len(names) - 150} জন"
        await context.bot.send_message(chat_id, card("অনুমোদিত ইউজার", f"মোট: <b>{len(names)}</b> জন\n{shown}",
                                                     icon="📋"), reply_markup=admin_section("access")[1])
        return
    if data == "adm:update":
        context.user_data["flow"] = {"name": "adm_update", "step": "file", "data": {}}
        keep = "স্থায়ী ডিস্ক ✅" if updater.HAS_DISK else "অটো ভল্ট (পিন করা বার্তা) ✅"
        await context.bot.send_message(chat_id, card(
            "বট আপডেট", f"শুধু বদলানো <code>.py</code> ফাইল বা <code>.zip</code> পাঠান।\nডাটা সুরক্ষা: {keep}", icon="🚀"),
            reply_markup=InlineKeyboardMarkup([[btn("↩️ মূল কোডে ফিরুন", "adm:rollback")], [btn("✖ বাতিল", "flowcancel")]]))
        return
    if data == "adm:rollback":
        updater.rollback()
        await restart_bot(context, chat_id)
        return
    if data == "adm:bulkprice":
        context.user_data["flow"] = {"name": "adm_bulkprice", "step": "text", "data": {}}
        await context.bot.send_message(chat_id, "প্রতি লাইনে <code>প্যানেলআইডি=দাম</code> লিখুন (প্রতি ১০০০)।\n"
                                       "<code>7711=0.50</code>", reply_markup=cancel_kb())
        return
    if data == "adm:drip":
        await send_pick(context, chat_id, "drip", "ড্রিপ-ফিড অন/অফ (💧 = অন)", "💧")
        return
    if data.startswith("drip:"):
        with closing(db()) as c:
            if data[5:] in ("*1", "*0"):
                c.execute("UPDATE services SET dripfeed = ?", (int(data[-1]),))
            else:
                c.execute("UPDATE services SET dripfeed = 1 - dripfeed WHERE key = ?", (data[5:],))
        try:
            await q.edit_message_reply_markup(pick_markup("drip", context.user_data.get("page", 0)))
        except BadRequest:
            pass
        return
    if data.startswith("al:"):
        _, action, page = data.split(":")
        context.user_data["page"] = int(page)
        try:
            await q.edit_message_reply_markup(pick_markup(action, int(page)))
        except BadRequest:
            pass
        return
    if data == "adm:m:home":
        home = admin_home()
        await admin_show(q, context, home["text"], home["reply_markup"])
        return
    if data.startswith("adm:m:"):
        sec = admin_section(data.split(":", 2)[2])
        if sec:
            await admin_show(q, context, sec[0], sec[1])
        return

    if data.startswith("scr:"):
        await send_scope_card(context, chat_id, data.split(":", 1)[1])
        return
    if data == "adm:svcvoice":
        await send_pick(context, chat_id, "svcvoice", "কোন সার্ভিসের ভয়েস দিবেন?", "🎙")
        return
    if data.startswith("svcvoice:"):
        await send_scope_card(context, chat_id, "svc:" + data.split(":", 1)[1])
        return
    if data.startswith("imgset:") or data.startswith("voiceset:"):
        kind, scope = data.split(":", 1)
        if kind == "imgset":
            context.user_data["flow"] = {"name": "adm_imgset", "step": "photo", "data": {"scope": scope}}
            prompt = card("স্ক্রিনের ছবি", f"<b>{h(scope_label(scope))}</b>-এর জন্য একটি <b>ছবি</b> পাঠান।",
                          icon="🖼")
        else:
            context.user_data["flow"] = {"name": "adm_voiceset", "step": "voice", "data": {"scope": scope}}
            prompt = card("স্ক্রিনের ভয়েস", f"<b>{h(scope_label(scope))}</b>-এর জন্য একটি <b>ভয়েস বার্তা</b> "
                          "(Voice note) পাঠান।\nMP3 বা অডিও ফাইল হলে সেটিও চলবে।", icon="🎙")
        await context.bot.send_message(chat_id, prompt, reply_markup=cancel_kb())
        return
    if data.startswith("imgdel:") or data.startswith("voicedel:"):
        kind, scope = data.split(":", 1)
        clear_scope(scope, "img" if kind == "imgdel" else "voice")
        await send_scope_card(context, chat_id, scope)
        return

    prompts = {
        "adm:addbal": ("adm_adjust", {"mode": "add"},
                       card("ব্যালেন্স যোগ", "ইউজারের <b>ইউজারনেম</b>, <b>আইডি</b> বা <b>নম্বর</b> লিখুন।", icon="➕")),
        "adm:subbal": ("adm_adjust", {"mode": "sub"},
                       card("ব্যালেন্স কাটা", "ইউজারের <b>ইউজারনেম</b> বা <b>আইডি</b> লিখুন।", icon="➖")),
        "adm:ban": ("adm_ban", {}, card("ইউজার ব্যান", "ইউজারনেম, আইডি বা নম্বর লিখুন।", icon="🚫")),
        "adm:unban": ("adm_unban", {}, card("ইউজার আনব্যান", "ইউজারনেম বা আইডি লিখুন।", icon="✅")),
        "adm:dm": ("adm_dm", {}, card("ব্যক্তিগত মেসেজ", "ইউজারনেম, আইডি বা নম্বর লিখুন।", icon="✉️")),
        "adm:userinfo": ("adm_userinfo", {}, card("ইউজার তথ্য", "ইউজারনেম বা আইডি লিখুন।", icon="👤")),
        "adm:orderfind": ("adm_orderfind", {}, card("অর্ডার খুঁজুন", "অর্ডার নম্বর লিখুন (যেমন 54000123)।", icon="🔎")),
    }
    if data in prompts:
        name, d, text = prompts[data]
        context.user_data["flow"] = {"name": name, "step": "ident", "data": d}
        await context.bot.send_message(chat_id, text, reply_markup=cancel_kb())
        return

    if data == "adm:codenew":
        context.user_data["flow"] = {"name": "adm_codenew", "step": "code", "data": {}}
        await context.bot.send_message(chat_id, card("নতুন রিডিম কোড", "কোডের নাম লিখুন (ইংরেজি অক্ষর, সংখ্যা, _)।", icon="🎁"),
                                       reply_markup=cancel_kb())
        return
    if data == "adm:codedel":
        context.user_data["flow"] = {"name": "adm_codedel", "step": "code", "data": {}}
        await context.bot.send_message(chat_id, card("কোড বন্ধ", "যে কোডটি বন্ধ করবেন তার নাম লিখুন।", icon="⛔"),
                                       reply_markup=cancel_kb())
        return
    if data == "adm:codes":
        await send_codes(context, chat_id)
        return
    if data == "adm:users":
        await send_users(context, chat_id)
        return
    if data == "adm:svclist":
        await send_services(context, chat_id)
        return
    if data == "adm:chtest":
        lines = []
        for kind, label in (("public", "চ্যানেল ১"), ("detail", "চ্যানেল ২")):
            target = channel_setting(kind)
            if not target:
                lines.append(f"{label}: সেট করা নেই")
                continue
            try:
                await context.bot.send_message(target_value(target), "✅ চ্যানেল সংযুক্ত। বার্তা পৌঁছাচ্ছে।")
                lines.append(f"{label} (<code>{h(target)}</code>): ✅ বার্তা গেছে")
            except Exception as e:
                lines.append(f"{label} (<code>{h(target)}</code>): ❌ {h(e)}")
        jc = join_channel()
        if jc:
            try:
                m = await context.bot.get_chat_member(target_value(jc), context.bot.id)
                lines.append(f"জয়েন চ্যানেল: {'✅ বট অ্যাডমিন' if m.status in ('administrator', 'creator') else '❌ বট অ্যাডমিন নয়'}")
            except Exception as e:
                lines.append(f"জয়েন চ্যানেল: ❌ {h(e)}")
        await context.bot.send_message(chat_id, card("চ্যানেল পরীক্ষা", "\n".join(lines), icon="🧪"),
                                       reply_markup=admin_home()["reply_markup"])
        return

    if data == "adm:panelbal":
        try:
            resp = await panel({"action": "balance"})
            await context.bot.send_message(
                chat_id,
                card("প্যানেল ব্যালেন্স", f"{h(resp.get('balance', '?'))} {h(resp.get('currency', ''))}", icon="🏦"),
                reply_markup=admin_home()["reply_markup"],
            )
        except httpx.HTTPError as e:
            await context.bot.send_message(chat_id, card("সংযোগ নেই", h(e), icon="❌"),
                                           reply_markup=admin_home()["reply_markup"])
        return

    if data == "adm:newcat":
        context.user_data["flow"] = {"name": "adm_newcat", "step": "name", "data": {}}
        await context.bot.send_message(
            chat_id,
            card("নতুন ক্যাটাগরি",
                 "ক্যাটাগরির নাম লিখুন। উদাহরণ: <code>Telegram</code>, <code>WhatsApp</code>, <code>IMO</code>, "
                 "<code>TikTok</code>।\nনাম লিখলে লোগো ও ইমোজি নিজে থেকে তৈরি হবে।", icon="🆕"),
            reply_markup=cancel_kb())
        return
    if data == "adm:cats":
        await send_categories(context, chat_id)
        return

    if data.startswith("cat:"):
        await send_category_detail(context, chat_id, data.split(":", 1)[1])
        return
    if data.startswith("catsvc:"):
        name = data.split(":", 1)[1]
        context.user_data["flow"] = {"name": "adm_svcadd", "step": "name", "data": {"cat": name}}
        await context.bot.send_message(
            chat_id,
            card("নতুন সার্ভিস", f"ক্যাটাগরি: <b>{h(name)}</b>\nসার্ভিসের নাম লিখুন (যেমন Post Views বা Members)।", icon="🛍"),
            reply_markup=cancel_kb())
        return
    if data.startswith("catrefill:"):
        _, name, mode = data.split(":", 2)
        if mode == "off":
            set_category_refill(name, 0)
            await context.bot.send_message(chat_id, card("রিফিল বন্ধ", f"<b>{h(name)}</b>-এর রিফিল বন্ধ করা হয়েছে।", icon="⛔"),
                                           reply_markup=admin_home()["reply_markup"])
        else:
            context.user_data["flow"] = {"name": "adm_catrefill", "step": "days", "data": {"cat": name}}
            await context.bot.send_message(chat_id, card("রিফিল সময়সীমা", "কত দিনের জন্য রিফিল চালু থাকবে? (দিন সংখ্যা লিখুন)",
                                                         icon="🔄"), reply_markup=cancel_kb())
        return
    if data.startswith("catlogo:"):
        name = data.split(":", 1)[1]
        context.user_data["flow"] = {"name": "adm_catlogo", "step": "photo", "data": {"cat": name}}
        await context.bot.send_message(chat_id, card("লোগো বদলান", f"<b>{h(name)}</b>-এর নতুন লোগো ছবি পাঠান।", icon="🖼"),
                                       reply_markup=cancel_kb())
        return
    if data.startswith("catdel:"):
        name = data.split(":", 1)[1]
        deactivate_category(name)
        await context.bot.send_message(chat_id, card("ক্যাটাগরি বন্ধ", f"<b>{h(name)}</b> বন্ধ করা হয়েছে।", icon="🗑"),
                                       reply_markup=admin_home()["reply_markup"])
        return
    if data.startswith("newcat_refill:"):
        flow = context.user_data.get("flow")
        if not flow or flow["name"] != "adm_newcat" or flow["step"] != "refill":
            await context.bot.send_message(chat_id, card("আগে নাম দিন", "নতুন ক্যাটাগরি শুরু করতে নাম লিখুন।", icon="⚠️"),
                                           reply_markup=cancel_kb())
            return
        if data.endswith(":off"):
            await finish_newcat(context, chat_id, flow, 0)
        else:
            flow["step"] = "days"
            await context.bot.send_message(chat_id, card("রিফিল সময়সীমা", "কত দিনের জন্য রিফিল দেওয়া হবে? (দিন সংখ্যা লিখুন)",
                                                         icon="🔄"), reply_markup=cancel_kb())
        return

    if data.startswith("svcemo:"):
        flow = context.user_data.get("flow")
        if not flow or flow["name"] != "adm_svcadd" or flow["step"] != "emoji":
            await context.bot.send_message(chat_id, card("আগে সার্ভিসের নাম দিন", "নতুন সার্ভিস শুরু করতে নাম লিখুন।",
                                                         icon="⚠️"), reply_markup=cancel_kb())
            return
        val = data.split(":", 1)[1]
        if val == "default":
            emoji = cat_emoji(flow["data"]["cat"])
        else:
            try:
                emoji = EMOJI_CHOICES[int(val)]
            except (ValueError, IndexError):
                return
        flow["data"]["emoji"] = emoji
        flow["step"] = "panel"
        await context.bot.send_message(
            chat_id,
            card("প্যানেল আইডি", f"{emoji}  ইমোজি সেট হয়েছে।\nওয়েবসাইটের সার্ভিস আইডি লিখুন (যেমন 14759 বা 147.59)।",
                 icon="🔢"),
            reply_markup=cancel_kb())
        return

    if data.startswith("svcprice:") or data.startswith("svcdel:") or data.startswith("svcphoto:"):
        action, key = data.split(":", 1)
        srv = get_service(key)
        if not srv:
            await context.bot.send_message(chat_id, card("সার্ভিস নেই", "এটি খুঁজে পাওয়া যায়নি।", icon="⚠️"),
                                           reply_markup=admin_home()["reply_markup"])
            return
        if action == "svcprice":
            context.user_data["flow"] = {"name": "adm_svcprice", "step": "price", "data": {"key": key}}
            await context.bot.send_message(chat_id, card("প্রাইস বদল", f"<b>{h(service_title(srv))}</b>\nবর্তমান: "
                                                         f"{money(srv['price'])} / ১০০০\n\nনতুন মূল্য লিখুন।", icon="💰"),
                                           reply_markup=cancel_kb())
        elif action == "svcphoto":
            context.user_data["flow"] = {"name": "adm_svcphoto", "step": "photo", "data": {"key": key}}
            await context.bot.send_message(chat_id, card("সার্ভিসের ছবি", f"<b>{h(service_title(srv))}</b>-এর জন্য ছবি পাঠান।",
                                                         icon="🖼"), reply_markup=cancel_kb())
        else:
            deactivate_service(key)
            await context.bot.send_message(chat_id, card("সার্ভিস বন্ধ", f"<b>{h(service_title(srv))}</b> বন্ধ করা হয়েছে।",
                                                         icon="🗑"), reply_markup=admin_home()["reply_markup"])
        return

    if data == "adm:svcphoto":
        await send_pick(context, chat_id, "svcphoto", "কোন সার্ভিসের ছবি দিবেন?", "🖼")
        return
    if data == "adm:svcprice":
        await send_pick(context, chat_id, "svcprice", "কোন সার্ভিসের প্রাইস বদলাবেন?", "💰")
        return
    if data == "adm:svcdel":
        await send_pick(context, chat_id, "svcdel", "কোন সার্ভিসটি বন্ধ করবেন?", "🗑")
        return

    if data.startswith("chset:"):
        kind = data.split(":", 1)[1]
        context.user_data["flow"] = {"name": "adm_chset", "step": "value", "data": {"kind": kind}}
        label = "চ্যানেল ১ (সকল ইউজার)" if kind == "public" else "চ্যানেল ২ (শুধু অ্যাডমিন)"
        await context.bot.send_message(chat_id, card(label, "চ্যানেলের <code>@username</code> বা আইডি পাঠান।\n"
                                                     "বটকে ওই চ্যানেলের অ্যাডমিন বানাতে হবে।\nবন্ধ করতে <code>off</code> লিখুন।",
                                                     icon="📣"), reply_markup=cancel_kb())
        return
    if data == "adm:join":
        context.user_data["flow"] = {"name": "adm_join", "step": "value", "data": {}}
        await context.bot.send_message(chat_id, card("বাধ্যতামূলক জয়েন", "যে চ্যানেলে জয়েন বাধ্যতামূলক, তার "
                                                     "<code>@username</code> পাঠান।\nবন্ধ করতে <code>off</code> লিখুন।",
                                                     icon="🔐"), reply_markup=cancel_kb())
        return
    if data == "adm:ordset":
        await context.bot.send_message(chat_id, order_settings_text(), reply_markup=InlineKeyboardMarkup([
            [btn("✏️ প্রিফিক্স বদলাও", "adm:ordprefix"), btn("🔁 মোড বদলাও", "adm:ordmode")],
            [btn("‹ ফিরে যান", "adm:m:settings")]]))
        return
    if data == "adm:ordprefix":
        context.user_data["flow"] = {"name": "adm_ordset", "step": "prefixes", "data": {}}
        await context.bot.send_message(chat_id, card("প্রিফিক্স", "নতুন প্রিফিক্স লিখুন, কমা দিয়ে। উদাহরণ: <code>54,18</code>",
                                                     icon="✏️"), reply_markup=cancel_kb())
        return
    if data == "adm:ordmode":
        set_setting("order_no_mode", "panel" if order_mode() == "bot" else "bot")
        await context.bot.send_message(chat_id, order_settings_text(), reply_markup=admin_home()["reply_markup"])
        return
    if data == "adm:loadanim":
        context.user_data["flow"] = {"name": "adm_loadanim", "step": "media", "data": {}}
        await context.bot.send_message(chat_id, card("লোডিং GIF", "একটি GIF বা ছোট ভিডিও পাঠান। অর্ডার ও রিফিলের সময় "
                                                     "এটি দেখাবে।\nবন্ধ করতে <code>off</code> লিখুন।", icon="🎞"),
                                       reply_markup=cancel_kb())
        return
    if data.startswith("gen:"):
        kind = data.split(":", 1)[1]
        context.user_data["flow"] = {"name": "adm_general", "step": "value", "data": {"kind": kind}}
        prompts_gen = {
            "brand": f"🏷 নতুন ব্র্যান্ড নাম লিখুন (১-৪০ অক্ষর)। বর্তমান: <b>{h(brand()) or 'নেই'}</b>",
            "support": "👤 সাপোর্ট ইউজারনেম লিখুন (@ সহ বা ছাড়া)। বন্ধ করতে <code>off</code> লিখুন।",
        }
        await context.bot.send_message(chat_id, card("সাধারণ সেটিং", prompts_gen[kind], icon="⚙️"), reply_markup=cancel_kb())
        return

    if data == "adm:close":
        context.user_data.pop("flow", None)
        await context.bot.send_message(chat_id, card("প্যানেল বন্ধ", "আবার খুলতে /admin লিখুন।", icon="🔒"))
        return

    if data in ("ban_perm_yes", "ban_perm_no"):
        await ban_choice_route(q, context, data, chat_id)
        return


def scope_label(scope):
    if scope.startswith("cat:"):
        return f"ক্যাটাগরি: {scope[4:]}"
    if scope.startswith("svc:"):
        srv = get_service(scope[4:])
        return f"সার্ভিস: {service_title(srv)}" if srv else scope
    return f"স্ক্রিন: {LABELS.get(scope, scope)}"


def scope_image(scope):
    if scope.startswith("cat:"):
        return category_logo(scope[4:])
    if scope.startswith("svc:"):
        srv = get_service(scope[4:])
        return srv["photo_id"] if srv else None
    return image_ref(scope)


def scope_back(scope):
    if scope.startswith("cat:"):
        return scope
    if scope.startswith("svc:"):
        return "adm:svcvoice"
    return "adm:m:media"


def clear_scope(scope, kind):
    if kind == "voice":
        clear_voice(scope)
    elif scope.startswith("cat:"):
        set_setting(logo_key(scope[4:]), "")
    elif scope.startswith("svc:"):
        set_service_photo(scope[4:], None)
    else:
        set_image(scope, "")


async def send_scope_card(context, chat_id, scope):
    img = "✅ আছে" if scope_image(scope) else "❌ নেই (ডিফল্ট ছবি যাবে)"
    voice = "✅ আছে" if voice_ref([scope]) else "❌ নেই"
    body = f"📂 {h(scope_label(scope))}\n🖼 ছবি: {img}\n🎙 ভয়েস: {voice}"
    kb = InlineKeyboardMarkup([
        [btn("🖼 ছবি দিন", f"imgset:{scope}"), btn("🗑 ছবি মুছুন", f"imgdel:{scope}")],
        [btn("🎙 ভয়েস দিন", f"voiceset:{scope}"), btn("🗑 ভয়েস মুছুন", f"voicedel:{scope}")],
        [btn("‹ ফিরে যান", scope_back(scope))],
    ])
    await context.bot.send_message(chat_id, card("স্ক্রিন সেটিং", body, icon="🖼"), reply_markup=kb)


async def send_pick(context, chat_id, action, title, icon):
    srvs = list_services(active_only=True)
    if not srvs:
        await context.bot.send_message(chat_id, card("সার্ভিস নেই", "প্রথমে একটি ক্যাটাগরি ও সার্ভিস যোগ করুন।", icon="⚠️"),
                                       reply_markup=admin_home()["reply_markup"])
        return
    context.user_data["page"] = 0
    await context.bot.send_message(chat_id, card(title, "একটি সার্ভিস বেছে নিন।", icon=icon),
                                   reply_markup=pick_markup(action, 0))


def pick_markup(action, page):
    rows = [[btn(f"{'💧' if x['dripfeed'] else x['emoji']} {x['panel_id']} · {money(x['price'])} · {x['name']}",
                 f"{action}:{x['key']}")] for x in list_services()]
    extra = [[btn("💧 সব অন", "drip:*1"), btn("সব অফ", "drip:*0")]] if action == "drip" else []
    return InlineKeyboardMarkup(pager(rows, f"al:{action}:", page) + extra + [[btn("✖ বাতিল", "flowcancel")]])


async def send_categories(context, chat_id):
    cats = list_categories()
    if not cats:
        await context.bot.send_message(chat_id, card("ক্যাটাগরি নেই", "‘নতুন ক্যাটাগরি’ দিয়ে শুরু করুন।", icon="🗂"),
                                       reply_markup=admin_home()["reply_markup"])
        return
    kb = [[btn(f"{cat_emoji(c['name'])} {c['name']}", f"cat:{c['name']}")] for c in cats[-90:]]
    kb.append([btn("‹ ফিরে যান", "adm:m:home")])
    await context.bot.send_message(chat_id, card("ক্যাটাগরি তালিকা", "একটি ক্যাটাগরি বেছে নিন।", icon="🗂"),
                                   reply_markup=InlineKeyboardMarkup(kb))


async def send_category_detail(context, chat_id, name):
    cat = get_category(name)
    if not cat:
        await context.bot.send_message(chat_id, card("ক্যাটাগরি নেই", "এটি খুঁজে পাওয়া যায়নি।", icon="⚠️"))
        return
    refill = f"{cat['refill_days']} দিন" if cat["refill_days"] > 0 else "বন্ধ"
    count = len(list_services(active_only=False, platform=name))
    body = (f"📂 নাম: <b>{h(name)}</b>\n🖼 লোগো: {'আছে' if category_logo(name) else 'নেই'}\n"
            f"🔄 রিফিল: {refill}\n🛍 সার্ভিস সংখ্যা: {count}")
    kb = InlineKeyboardMarkup([
        [btn("➕ এখানে সার্ভিস যোগ", f"catsvc:{name}")],
        [btn("🔄 রিফিল চালু", f"catrefill:{name}:on"), btn("⛔ রিফিল বন্ধ", f"catrefill:{name}:off")],
        [btn("🖼 লোগো বদলান", f"catlogo:{name}"), btn("🗑 ক্যাটাগরি বন্ধ", f"catdel:{name}")],
        [btn("🎙 ক্যাটাগরির ভয়েস", f"scr:cat:{name}")],
        [btn("‹ ক্যাটাগরি তালিকা", "adm:cats")],
    ])
    await context.bot.send_message(chat_id, card("ক্যাটাগরির বিবরণ", body, icon=cat_emoji(name)), reply_markup=kb)


async def finish_newcat(context, chat_id, flow, days):
    name = flow["data"]["name"]
    context.user_data.pop("flow", None)
    created = add_category(name, days)
    logo_note = ""
    try:
        buf = make_logo_png(name)
        sent = await context.bot.send_photo(ADMIN_ID, buf, caption=f"🖼 {name} · স্বয়ংক্রিয় লোগো")
        set_setting(logo_key(name), sent.photo[-1].file_id)
        logo_note = "🖼 লোগো স্বয়ংক্রিয়ভাবে তৈরি হয়েছে।"
    except Exception as e:
        log.error("logo generation failed: %s", e)
        logo_note = "⚠️ লোগো তৈরি হয়নি, পরে লোগো বদলাতে পারবেন।"
    refill = f"{days} দিন" if days > 0 else "বন্ধ"
    body = (f"📂 ক্যাটাগরি: <b>{h(name)}</b>\n🎨 ইমোজি: {cat_emoji(name)}\n"
            f"🔄 রিফিল: {refill}\n{logo_note}")
    head = "ক্যাটাগরি যোগ হয়েছে" if created else "ক্যাটাগরি আপডেট হয়েছে"
    kb = InlineKeyboardMarkup([
        [btn("➕ এখানে সার্ভিস যোগ", f"catsvc:{name}")],
        [btn("‹ প্যানেলে ফিরে যান", "adm:m:home")],
    ])
    await context.bot.send_message(chat_id, card(head, body, icon="✅"), reply_markup=kb)


async def send_users(context, chat_id):
    rows = all_users()
    if not rows:
        await context.bot.send_message(chat_id, card("ইউজার নেই", "এখনো কোনো ইউজার বট চালু করেনি।", icon="👥"),
                                       reply_markup=admin_home()["reply_markup"])
        return
    lines = [
        f"<code>{r['id']}</code> · {h(full_name(r))} · @{h(r['username'] or '-')} · {money(r['balance'])} · "
        f"{'🚫' if r['is_banned'] else '✅'}"
        for r in rows
    ]
    await context.bot.send_message(chat_id, card("ইউজার তালিকা", f"মোট: <b>{len(rows)}</b> জন", icon="👥"))
    for i in range(0, len(lines), 25):
        await context.bot.send_message(chat_id, "\n".join(lines[i:i + 25]))


async def send_codes(context, chat_id):
    rows = list_codes()
    if not rows:
        await context.bot.send_message(chat_id, card("কোড নেই", "এখনো কোনো রিডিম কোড তৈরি হয়নি।", icon="🎁"),
                                       reply_markup=admin_home()["reply_markup"])
        return
    lines = []
    for r in rows:
        limit = "∞" if r["max_uses"] == 0 else str(r["max_uses"])
        ok = r["active"] and (r["max_uses"] == 0 or r["used_count"] < r["max_uses"])
        lines.append(f"{'🟢' if ok else '🔴'} <code>{h(r['code'])}</code> · {money(r['amount'])} · "
                     f"ব্যবহার {r['used_count']}/{limit}")
    await context.bot.send_message(chat_id, card("রিডিম কোড", "\n".join(lines), icon="🎁"),
                                   reply_markup=admin_home()["reply_markup"])


async def send_services(context, chat_id):
    rows = list_services(active_only=False)
    if not rows:
        await context.bot.send_message(chat_id, card("সার্ভিস নেই", "প্রথমে একটি ক্যাটাগরি যোগ করুন।", icon="🛍"),
                                       reply_markup=admin_home()["reply_markup"])
        return
    lines = []
    for r in rows:
        mx = r["max_qty"] or "সীমাহীন"
        lines.append(
            f"{r['emoji']} <b>{h(service_title(r))}</b> {'' if r['active'] else '(বন্ধ)'}\n"
            f"   প্যানেল আইডি: <code>{h(r['panel_id'])}</code> · {money(r['price'])} / ১০০০\n"
            f"   সীমা: {r['min_qty']} – {mx}"
        )
    for i in range(0, len(lines), 15):
        await context.bot.send_message(chat_id, "\n".join(lines[i:i + 15]),
                                       reply_markup=admin_home()["reply_markup"] if i + 15 >= len(lines) else None)
        if i >= 135:
            await context.bot.send_message(chat_id, f"আরও {len(lines) - 150}টি আছে। আইডি দিয়ে দাম বদলাতে পারবেন।")
            break
        await asyncio.sleep(0.3)


async def ban_choice_route(q, context, data, chat_id):
    flow = context.user_data.get("flow")
    if not flow or flow["name"] != "adm_ban" or flow["step"] != "choice":
        await context.bot.send_message(chat_id, card("আগে ইউজার নির্বাচন", "ইউজারনেম বা আইডি লিখুন।", icon="⚠️"),
                                       reply_markup=admin_home()["reply_markup"])
        return
    uid = flow["data"]["uid"]
    if data == "ban_perm_yes":
        set_ban(uid, None, 1)
        context.user_data.pop("flow", None)
        await context.bot.send_message(chat_id, card("স্থায়ী ব্যান", f"<code>{uid}</code> স্থায়ীভাবে ব্যান হয়েছে।", icon="🚫"),
                                       reply_markup=admin_home()["reply_markup"])
        await notify_key(context, uid, "banned_perm")
    else:
        flow["step"] = "days"
        await context.bot.send_message(chat_id, card("নির্দিষ্ট দিন", "কত দিনের জন্য ব্যান করবেন? (দিন সংখ্যা লিখুন)",
                                                     icon="⏳"), reply_markup=cancel_kb())


# ============================================================
# Text flows
# ============================================================
async def flow_redeem(update, context, flow):
    code = update.message.text.strip().upper()
    context.user_data.pop("flow", None)
    await do_redeem(context, update.message.chat.id, update.effective_user.id, code)


async def flow_order(update, context, flow):
    text = update.message.text.strip()
    chat_id = update.message.chat.id
    uid = update.effective_user.id
    lang = L(uid)
    if flow["step"] == "link":
        found = get_service(flow["data"]["key"])
        if not link_ok(found["platform"] if found else "", text):
            await update.message.reply_text(tr(lang, "link_invalid"))
            return
        flow["data"]["link"] = text
        srv = get_service(flow["data"]["key"])
        if not srv or not srv["active"]:
            context.user_data.pop("flow", None)
            await context.bot.send_message(
                chat_id, card(tr(lang, "svc_gone_title"), tr(lang, "svc_gone_body"), icon="⚠️", lang=lang),
                reply_markup=main_menu(lang))
            return
        flow["step"] = "qty"
        await send_qty_prompt(context, chat_id, srv, lang)
    elif flow["step"] == "qty":
        if not text.isdigit():
            await update.message.reply_text(tr(lang, "numbers_only"))
            return
        await set_qty_summary(context, chat_id, flow, int(text), uid, lang)
    elif flow["step"] in ("runs", "interval") and text.isdigit():
        await drip_value(context, chat_id, flow, int(text), uid, lang)
    else:
        await update.message.reply_text(tr(lang, "use_buttons"))


async def flow_adm_adjust(update, context, flow):
    text = update.message.text.strip()
    if flow["step"] == "ident":
        row = find_user(text)
        if not row:
            await update.message.reply_text(card("ইউজার নেই", "এই পরিচয়ে ইউজার পাওয়া যায়নি। আবার লিখুন।", icon="⚠️"),
                                            reply_markup=cancel_kb())
            return
        flow["data"]["uid"] = row["id"]
        flow["step"] = "amount"
        verb = "যোগ" if flow["data"]["mode"] == "add" else "কাটা"
        await update.message.reply_text(
            card("পরিমাণ", f"ইউজার: <b>{h(full_name(row))}</b>\nবর্তমান ব্যালেন্স: {money(row['balance'])}\n\n"
                 f"কত টাকা {verb} করবেন? (সংখ্যা লিখুন)", icon="💰"),
            reply_markup=cancel_kb())
        return
    try:
        amt = float(text)
        assert amt > 0
    except (ValueError, AssertionError):
        await update.message.reply_text("⚠️ সঠিক পরিমাণ লিখুন (০-এর বেশি সংখ্যা)।", reply_markup=cancel_kb())
        return
    uid = flow["data"]["uid"]
    context.user_data.pop("flow", None)
    if flow["data"]["mode"] == "add":
        adjust_balance(uid, amt, "deposit", "অ্যাডমিন যোগ")
        head, key = f"{money(amt)} যোগ হয়েছে", "notify_added"
    else:
        adjust_balance(uid, -amt, "withdraw", "অ্যাডমিন কাটা")
        head, key = f"{money(amt)} কাটা হয়েছে", "notify_cut"
    bal = get_user(uid)["balance"]
    await update.message.reply_text(card("সফল", f"<code>{uid}</code> · {head}\nনতুন ব্যালেন্স: <b>{money(bal)}</b>", icon="✅"),
                                    reply_markup=admin_home()["reply_markup"])
    await notify_key(context, uid, key, amt=money(amt), bal=money(bal))


async def flow_adm_ban(update, context, flow):
    text = update.message.text.strip()
    if flow["step"] == "ident":
        row = find_user(text)
        if not row:
            await update.message.reply_text(card("ইউজার নেই", "এই পরিচয়ে ইউজার পাওয়া যায়নি।", icon="⚠️"),
                                            reply_markup=cancel_kb())
            return
        flow["data"]["uid"] = row["id"]
        flow["step"] = "choice"
        await update.message.reply_text(
            card("ব্যান ধরন", f"ইউজার: <b>{h(full_name(row))}</b> (<code>{row['id']}</code>)\n\nস্থায়ী ব্যান হবে?", icon="🚫"),
            reply_markup=InlineKeyboardMarkup([
                [btn("♾ স্থায়ী", "ban_perm_yes"), btn("⏳ নির্দিষ্ট দিন", "ban_perm_no")],
                [btn("✖ বাতিল", "flowcancel")],
            ]),
        )
    elif flow["step"] == "choice":
        await update.message.reply_text("▸ নিচের বাটন থেকে বেছে নিন।")
    elif flow["step"] == "days":
        if not text.isdigit() or int(text) <= 0:
            await update.message.reply_text("⚠️ সঠিক দিন সংখ্যা লিখুন।", reply_markup=cancel_kb())
            return
        days = int(text)
        uid = flow["data"]["uid"]
        until = now_dt() + timedelta(days=days)
        set_ban(uid, until.isoformat(), 1)
        context.user_data.pop("flow", None)
        await update.message.reply_text(
            card("সাময়িক ব্যান", f"<code>{uid}</code> · {days} দিন\nশেষ: {until.strftime('%d %b %Y, %I:%M %p')}", icon="⏳"),
            reply_markup=admin_home()["reply_markup"])
        await notify_key(context, uid, "notify_ban_days", days=days)


async def flow_adm_dm(update, context, flow):
    """একজন নির্দিষ্ট ইউজারকে সরাসরি মেসেজ। প্রথমে ইউজার, তারপর মেসেজ।"""
    text = update.message.text.strip()
    if flow["step"] == "ident":
        row = find_user(text)
        if not row:
            await update.message.reply_text(card("ইউজার নেই", "এই পরিচয়ে ইউজার পাওয়া যায়নি।", icon="⚠️"),
                                            reply_markup=cancel_kb())
            return
        flow["data"]["uid"] = row["id"]
        flow["step"] = "text"
        await update.message.reply_text(card(
            "মেসেজ লিখুন", f"প্রাপক: <b>{h(full_name(row))}</b> (<code>{row['id']}</code>)\n\n"
                           "এখন যে মেসেজটি পাঠাতে চান লিখুন।", icon="✉️"), reply_markup=cancel_kb())
        return
    uid = flow["data"]["uid"]
    context.user_data.pop("flow", None)
    try:
        await context.bot.send_message(uid, h(text))
    except Exception as e:
        log.warning("personal message to %s failed: %s", uid, e)
        await update.message.reply_text(card(
            "মেসেজ যায়নি", f"ইউজার <code>{uid}</code> বট ব্লক করে থাকতে পারেন।\n<code>{h(str(e)[:200])}</code>",
            icon="❌"), reply_markup=admin_home()["reply_markup"])
        return
    await update.message.reply_text(card("মেসেজ পাঠানো হয়েছে", f"প্রাপক: <code>{uid}</code>", icon="✅"),
                                    reply_markup=admin_home()["reply_markup"])


async def flow_adm_unban(update, context, flow):
    row = find_user(update.message.text)
    if not row:
        await update.message.reply_text(card("ইউজার নেই", "এই পরিচয়ে ইউজার পাওয়া যায়নি।", icon="⚠️"),
                                        reply_markup=cancel_kb())
        return
    set_ban(row["id"], None, 0)
    context.user_data.pop("flow", None)
    await update.message.reply_text(card("আনব্যান", f"<b>{h(full_name(row))}</b> আনব্যান হয়েছে।", icon="✅"),
                                    reply_markup=admin_home()["reply_markup"])
    await notify_key(context, row["id"], "notify_unban")


async def flow_adm_userinfo(update, context, flow):
    row = find_user(update.message.text)
    if not row:
        await update.message.reply_text(card("ইউজার নেই", "এই পরিচয়ে ইউজার পাওয়া যায়নি।", icon="⚠️"),
                                        reply_markup=cancel_kb())
        return
    context.user_data.pop("flow", None)
    await update.message.reply_text(user_info_text(row), reply_markup=admin_home()["reply_markup"])


async def flow_adm_orderfind(update, context, flow):
    row = find_order(update.message.text)
    if not row:
        await update.message.reply_text(card("অর্ডার নেই", "এই নম্বরে অর্ডার পাওয়া যায়নি।", icon="⚠️"),
                                        reply_markup=cancel_kb())
        return
    context.user_data.pop("flow", None)
    await update.message.reply_text(order_info_text(row), reply_markup=admin_home()["reply_markup"])


async def flow_adm_codenew(update, context, flow):
    text = update.message.text.strip()
    if flow["step"] == "code":
        code = text.upper()
        if not re.fullmatch(r"[A-Z0-9_]{3,32}", code):
            await update.message.reply_text("⚠️ কোড হতে হবে ৩-৩২ অক্ষরের (A-Z, 0-9, _)।", reply_markup=cancel_kb())
            return
        flow["data"]["code"] = code
        flow["step"] = "amount"
        await update.message.reply_text("💵 কোডের মূল্য কত? (সংখ্যা লিখুন)", reply_markup=cancel_kb())
    elif flow["step"] == "amount":
        try:
            amt = float(text)
            assert amt > 0
        except (ValueError, AssertionError):
            await update.message.reply_text("⚠️ সঠিক মূল্য লিখুন।", reply_markup=cancel_kb())
            return
        flow["data"]["amount"] = amt
        flow["step"] = "uses"
        await update.message.reply_text("👥 কতজন ইউজার নিতে পারবে? (সীমাহীনের জন্য 0)", reply_markup=cancel_kb())
    elif flow["step"] == "uses":
        if not text.isdigit():
            await update.message.reply_text("⚠️ শুধু সংখ্যা লিখুন (সীমাহীনের জন্য 0)।", reply_markup=cancel_kb())
            return
        d = flow["data"]
        context.user_data.pop("flow", None)
        if not create_code(d["code"], d["amount"], int(text)):
            await update.message.reply_text(card("আগে থেকেই আছে", "এই কোডটি ইতিমধ্যে তৈরি হয়েছে।", icon="⚠️"),
                                            reply_markup=admin_home()["reply_markup"])
            return
        limit = "সীমাহীন" if int(text) == 0 else text
        body = (f"🎁 কোড: <code>{h(d['code'])}</code>\n💵 মূল্য: {money(d['amount'])}\n"
                f"👥 ব্যবহার সীমা: {limit}\n\nপ্রতি ইউজার একবারই ব্যবহার করতে পারবে।")
        await update.message.reply_text(card("কোড তৈরি হয়েছে", body, icon="✅"),
                                        reply_markup=InlineKeyboardMarkup([[copy_btn("📋 কোড কপি", d["code"])]]
                                                                          + admin_home()["reply_markup"].inline_keyboard))


async def flow_adm_codedel(update, context, flow):
    code = update.message.text.strip().upper()
    context.user_data.pop("flow", None)
    if deactivate_code(code):
        await update.message.reply_text(card("কোড বন্ধ", f"<code>{h(code)}</code> বন্ধ করা হয়েছে।", icon="⛔"),
                                        reply_markup=admin_home()["reply_markup"])
    else:
        await update.message.reply_text(card("কোড নেই", "এই নামে কোড পাওয়া যায়নি।", icon="⚠️"),
                                        reply_markup=admin_home()["reply_markup"])


async def flow_adm_newcat(update, context, flow):
    text = update.message.text.strip()
    if flow["step"] == "name":
        name = cut(text, 44)
        if not name or not re.fullmatch(r"[\w .+-]{1,40}", name):
            await update.message.reply_text("⚠️ ক্যাটাগরির নাম ইংরেজি বা বাংলা অক্ষর ও সংখ্যায় লিখুন।",
                                            reply_markup=cancel_kb())
            return
        flow["data"]["name"] = name
        flow["step"] = "refill"
        await update.message.reply_text(
            card("রিফিল সুবিধা", f"<b>{h(name)}</b> ক্যাটাগরিতে রিফিল সুবিধা চালু করবেন?", icon="🔄"),
            reply_markup=InlineKeyboardMarkup([
                [btn("🟢 অন", "newcat_refill:on"), btn("⛔ অফ", "newcat_refill:off")],
                [btn("✖ বাতিল", "flowcancel")],
            ]))
    elif flow["step"] == "refill":
        await update.message.reply_text("▸ নিচের বাটন থেকে অন বা অফ বেছে নিন।")
    elif flow["step"] == "days":
        if not text.isdigit() or int(text) <= 0 or int(text) > 365:
            await update.message.reply_text("⚠️ ১ থেকে ৩৬৫ এর মধ্যে দিন সংখ্যা লিখুন।", reply_markup=cancel_kb())
            return
        await finish_newcat(context, update.message.chat.id, flow, int(text))


async def flow_adm_catrefill(update, context, flow):
    text = update.message.text.strip()
    if not text.isdigit() or int(text) <= 0 or int(text) > 365:
        await update.message.reply_text("⚠️ ১ থেকে ৩৬৫ এর মধ্যে দিন সংখ্যা লিখুন।", reply_markup=cancel_kb())
        return
    name = flow["data"]["cat"]
    set_category_refill(name, int(text))
    context.user_data.pop("flow", None)
    await update.message.reply_text(card("রিফিল চালু", f"<b>{h(name)}</b> · {text} দিন", icon="🔄"),
                                    reply_markup=admin_home()["reply_markup"])


async def finish_svcadd(message, context, d, photo_id):
    context.user_data.pop("flow", None)
    key = add_service(d["name"], d["cat"], d["panel_id"], d["price"], d["min_qty"], d["max_qty"], photo_id,
                      d.get("emoji"))
    srv = get_service(key)
    body = (f"📂 ক্যাটাগরি: <b>{h(d['cat'])}</b>\n{srv['emoji']} নাম: {h(d['name'])}\n"
            f"🔢 প্যানেল আইডি: <code>{h(d['panel_id'])}</code> (ইউজার দেখবে না)\n"
            f"💰 মূল্য: {money(d['price'])} / ১০০০\n📏 সীমা: {d['min_qty']} – {d['max_qty'] or 'সীমাহীন'}\n"
            f"🆔 কী: <code>{key}</code>")
    await message.reply_text(card("সার্ভিস যোগ হয়েছে", body, icon="✅"), reply_markup=admin_home()["reply_markup"])


async def flow_adm_svcadd(update, context, flow):
    text = update.message.text.strip()
    d = flow["data"]
    step = flow["step"]
    if step == "name":
        if not text:
            await update.message.reply_text("⚠️ নাম লিখুন।", reply_markup=cancel_kb())
            return
        d["name"] = text
        flow["step"] = "emoji"
        await ask_svc_emoji(context, update.message.chat.id, d["cat"])
    elif step == "emoji":
        await update.message.reply_text("▸ নিচের ইমোজি থেকে একটি বেছে নিন।", reply_markup=cancel_kb())
    elif step == "panel":
        if not re.fullmatch(r"\d+(\.\d+)?", text):
            await update.message.reply_text("⚠️ সার্ভিস আইডি সংখ্যায় লিখুন (যেমন 14759)।", reply_markup=cancel_kb())
            return
        d["panel_id"] = text
        flow["step"] = "price"
        await update.message.reply_text(card("মূল্য", "প্রতি ১০০০-এর বিক্রয় মূল্য লিখুন (যেমন 0.998)।", icon="💰"),
                                        reply_markup=cancel_kb())
    elif step == "price":
        try:
            d["price"] = float(text)
            assert d["price"] > 0
        except (ValueError, AssertionError):
            await update.message.reply_text("⚠️ সঠিক মূল্য লিখুন।", reply_markup=cancel_kb())
            return
        flow["step"] = "min"
        await update.message.reply_text(card("সর্বনিম্ন", "সর্বনিম্ন পরিমাণ লিখুন (সাধারণত 100)।", icon="📏"),
                                        reply_markup=cancel_kb())
    elif step == "min":
        if not text.isdigit() or int(text) <= 0:
            await update.message.reply_text("⚠️ সঠিক সংখ্যা লিখুন।", reply_markup=cancel_kb())
            return
        d["min_qty"] = int(text)
        flow["step"] = "max"
        await update.message.reply_text(card("সর্বোচ্চ", "সর্বোচ্চ পরিমাণ লিখুন (সীমাহীনের জন্য 0)।", icon="📐"),
                                        reply_markup=cancel_kb())
    elif step == "max":
        if not text.isdigit():
            await update.message.reply_text("⚠️ শুধু সংখ্যা লিখুন (সীমাহীনের জন্য 0)।", reply_markup=cancel_kb())
            return
        d["max_qty"] = int(text)
        flow["step"] = "photo"
        await update.message.reply_text(card("ছবি (ঐচ্ছিক)", "সার্ভিসের নিজস্ব ছবি পাঠান। না চাইলে <code>skip</code> লিখুন।",
                                             icon="🖼"), reply_markup=cancel_kb())
    elif step == "photo":
        if text.lower() == "skip":
            await finish_svcadd(update.message, context, d, None)
        else:
            await update.message.reply_text("⚠️ ছবি পাঠান, অথবা <code>skip</code> লিখুন।", reply_markup=cancel_kb())


async def flow_adm_svcprice(update, context, flow):
    try:
        price = float(update.message.text.strip())
        assert price > 0
    except (ValueError, AssertionError):
        await update.message.reply_text("⚠️ সঠিক মূল্য লিখুন।", reply_markup=cancel_kb())
        return
    key = flow["data"]["key"]
    set_service_price(key, price)
    context.user_data.pop("flow", None)
    srv = get_service(key)
    await update.message.reply_text(card("প্রাইস আপডেট", f"<b>{h(service_title(srv))}</b>\nনতুন মূল্য: "
                                         f"{money(price)} / ১০০০", icon="✅"), reply_markup=admin_home()["reply_markup"])


async def flow_adm_loadanim(update, context, flow):
    if update.message.text.strip().lower() == "off":
        set_setting("loading_anim", None)
        set_setting("loading_kind", None)
        context.user_data.pop("flow", None)
        await update.message.reply_text(card("GIF বন্ধ", "এখন থেকে স্পিনার অ্যানিমেশন দেখাবে।", icon="🎞"),
                                        reply_markup=admin_home()["reply_markup"])
    else:
        await update.message.reply_text("⚠️ একটি GIF বা ভিডিও পাঠান, অথবা <code>off</code> লিখুন।",
                                        reply_markup=cancel_kb())


async def _validate_bot_admin(update, context, target):
    try:
        chat = await context.bot.get_chat(target_value(target))
    except Exception:
        await update.message.reply_text(card("চ্যানেল পাওয়া যায়নি",
                                             "@username বা আইডি সঠিক কিনা দেখুন, এবং বটকে চ্যানেলে যোগ করুন।",
                                             icon="❌"), reply_markup=cancel_kb())
        return None
    try:
        member = await context.bot.get_chat_member(chat.id, context.bot.id)
        is_admin_there = member.status in ("administrator", "creator")
    except Exception:
        is_admin_there = False
    if not is_admin_there:
        await update.message.reply_text(card("বট অ্যাডমিন নয়",
                                             "বটকে এই চ্যানেলের অ্যাডমিন বানান (মেসেজ পাঠানোর অনুমতিসহ)।",
                                             icon="⚠️"), reply_markup=cancel_kb())
        return None
    value = f"@{chat.username}" if chat.username else str(chat.id)
    return chat, value


async def flow_adm_chset(update, context, flow):
    text = update.message.text.strip()
    kind = flow["data"]["kind"]
    if text.lower() == "off":
        set_setting(f"channel_{kind}", "off")
        context.user_data.pop("flow", None)
        await update.message.reply_text(card("চ্যানেল বন্ধ", "চ্যানেলটি বন্ধ করা হয়েছে।", icon="📣"),
                                        reply_markup=admin_home()["reply_markup"])
        return
    result = await _validate_bot_admin(update, context, normalize_channel_input(text))
    if not result:
        return
    chat, value = result
    set_setting(f"channel_{kind}", value)
    context.user_data.pop("flow", None)
    await update.message.reply_text(card("চ্যানেল সেট হয়েছে", f"<code>{h(value)}</code>", icon="✅"),
                                    reply_markup=admin_home()["reply_markup"])


async def flow_adm_join(update, context, flow):
    text = update.message.text.strip()
    if text.lower() == "off":
        set_setting("join_channel", "off")
        set_setting("join_link", "")
        _member_cache.clear()
        context.user_data.pop("flow", None)
        await update.message.reply_text(card("জয়েন বন্ধ", "বাধ্যতামূলক জয়েন বন্ধ করা হয়েছে।", icon="🔓"),
                                        reply_markup=admin_home()["reply_markup"])
        return
    result = await _validate_bot_admin(update, context, normalize_channel_input(text))
    if not result:
        return
    chat, value = result
    if chat.username:
        link = f"https://t.me/{chat.username}"
    else:
        try:
            link = await context.bot.export_chat_invite_link(chat.id)
        except Exception:
            await update.message.reply_text(card("লিংক তৈরি হয়নি",
                                                 "বটকে ‘Invite users’ অনুমতি দিন, অথবা চ্যানেলটি public করে @username দিন।",
                                                 icon="❌"), reply_markup=cancel_kb())
            return
    set_setting("join_channel", value)
    set_setting("join_link", link)
    _member_cache.clear()
    context.user_data.pop("flow", None)
    await update.message.reply_text(card("জয়েন চ্যানেল সেট", f"<code>{h(value)}</code>\n"
                                         "এখন থেকে জয়েন ছাড়া কেউ বট ব্যবহার করতে পারবে না।", icon="🔐"),
                                    reply_markup=admin_home()["reply_markup"])


async def flow_adm_ordset(update, context, flow):
    parts = [p.strip() for p in update.message.text.split(",") if p.strip()]
    if not parts or any((not p.isdigit()) or len(p) > 3 for p in parts):
        await update.message.reply_text("⚠️ প্রিফিক্স হতে হবে সংখ্যা, কমা দিয়ে আলাদা। উদাহরণ: <code>54,18</code>",
                                        reply_markup=cancel_kb())
        return
    set_setting("order_prefixes", ",".join(parts))
    context.user_data.pop("flow", None)
    await update.message.reply_text(order_settings_text(), reply_markup=admin_home()["reply_markup"])


async def flow_adm_general(update, context, flow):
    text = update.message.text.strip()
    kind = flow["data"]["kind"]
    if kind == "brand":
        if not text or len(text) > 40:
            await update.message.reply_text("⚠️ ব্র্যান্ড নাম ১-৪০ অক্ষরের মধ্যে লিখুন।", reply_markup=cancel_kb())
            return
        set_setting("brand_name", text)
        shown = f"<b>{h(text)}</b>"
    else:
        if text.lower() == "off":
            set_setting("support_username", "")
            shown = "বন্ধ"
        else:
            uname = text.lstrip("@").strip()
            if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{4,31}", uname):
                await update.message.reply_text("⚠️ সঠিক ইউজারনেম লিখুন (৫-৩২ অক্ষর, অক্ষর দিয়ে শুরু)।",
                                                reply_markup=cancel_kb())
                return
            set_setting("support_username", uname)
            shown = f"@{h(uname)}"
    context.user_data.pop("flow", None)
    await update.message.reply_text(card("সেটিং আপডেট", shown, icon="✅"), reply_markup=admin_home()["reply_markup"])


def user_info_text(row):
    st = user_stats(row["id"])
    uname = f"@{h(row['username'])}" if row["username"] else "—"
    body = (
        f"নাম: {h(full_name(row))}\n"
        f"ইউজারনেম: {uname}\n"
        f"আইডি: <code>{row['id']}</code>\n"
        f"যোগদান: {h(fmt_time(row['joined']))}\n"
        f"স্ট্যাটাস: {tr('bn', status_key(row))}\n"
        f"ভাষা: {'English' if row['lang'] == 'en' else 'বাংলা'}\n\n"
        f"বর্তমান ব্যালেন্স: <b>{money(row['balance'])}</b>\n"
        f"মোট জমা: {money(st['deposits'])}\n"
        f"মোট খরচ: {money(st['spent'])}\n"
        f"রিডিম থেকে: {money(st['redeems'])}\n"
        f"মোট অর্ডার: {st['orders']}"
    )
    return card("ইউজার তথ্য", body, icon="👤")


def order_info_text(r):
    user = get_user(r["user_id"])
    who = f"{h(full_name(user))} (<code>{r['user_id']}</code>)" if user else f"<code>{r['user_id']}</code>"
    srv = get_service(r["service_key"]) if r["service_key"] else None
    body = (
        f"ইউজার: {who}\n"
        f"ক্যাটাগরি: {h(srv['platform'] if srv else '—')}\n"
        f"সার্ভিস: {h(r['service_name'])}\n"
        f"লিংক: {h(r['link'])}\n"
        f"পরিমাণ: {r['quantity']}\n"
        f"মূল্য: {money(r['cost'])}\n"
        f"প্যানেল অর্ডার: <code>{h(r['panel_order'])}</code>\n"
        f"সময়: {h(fmt_time(r['created']))}\n"
        f"রিফিল: {h(refill_text(r, 'bn'))}"
    )
    return card(f"অর্ডার {order_label(r)}", body, icon="🔎")


async def import_route(q, context, data, chat_id):
    async def show(view):
        try:
            await q.edit_message_text(view[0], reply_markup=view[1])
        except BadRequest as e:
            if "not modified" not in str(e).lower():
                await context.bot.send_message(chat_id, view[0], reply_markup=view[1])

    if data == "adm:import":
        try:
            resp = await panel({"action": "services"})
        except httpx.HTTPError:
            resp = None
        items = parse_services(resp) if isinstance(resp, list) else {}
        if not items:
            await context.bot.send_message(chat_id, "❌ সার্ভিস আনা যায়নি। API URL ও Key দেখুন।")
            return
        st = context.user_data["imp"] = {"items": items, "sel": set(), "view": "cats", "page": 0, "list": []}
        text, kb = imp_home(st)
        await context.bot.send_message(chat_id, text, reply_markup=kb)
        return
    st = context.user_data.get("imp")
    if not st:
        await context.bot.send_message(chat_id, "⚠️ আবার '📥 প্যানেল থেকে আপলোড' চাপুন।")
        return
    parts = data.split(":")
    act = parts[1]
    if act in ("home", "all", "none"):
        context.user_data.pop("flow", None)
        if act != "home":
            st["sel"] = set(st["items"]) if act == "all" else set()
        await show(imp_home(st))
    elif act == "cats":
        st.update(view="cats", page=int(parts[2]))
        await show(imp_view(st))
    elif act == "cat":
        cat = imp_cats(st)[int(parts[2])]
        st.update(view="list", page=0, list=[k for k, x in st["items"].items() if x["cat"] == cat])
        await show(imp_view(st))
    elif act == "auto":
        context.user_data["flow"] = {"name": "adm_autosync", "step": "markup", "data": {}}
        await context.bot.send_message(
            chat_id, card("অটো সিঙ্ক", "প্যানেলের সব সার্ভিস আনা হবে। মার্কআপ শতাংশ লিখুন।\n"
                          "যেমন <b>50</b> লিখলে দাম = প্যানেল রেট + ৫০%।", icon="⚡"),
            reply_markup=cancel_kb())
    elif act == "autotoggle":
        set_setting("auto_add", "0" if auto_add_on() else "1")
        await show(imp_home(st))
    elif act in ("pg", "t", "listall"):
        if act == "pg":
            st["page"] = int(parts[2])
        elif act == "t":
            sid = parts[2]
            st["sel"] ^= {sid}
            if sid in st["sel"] and auto_add_on():
                n = import_services(st["items"], ui.sync_prices(st["items"], sync_markup(), only=[sid]))
                try:
                    await q.answer(f"✅ যোগ হয়েছে ({n})" if n else "⚠️ এই সার্ভিসের রেট নেই")
                except BadRequest:
                    pass
        elif set(st["list"]) <= st["sel"]:
            st["sel"] -= set(st["list"])
        else:
            st["sel"] |= set(st["list"])
        await show(imp_view(st))
    elif act == "search":
        context.user_data["flow"] = {"name": "adm_impsearch", "step": "text", "data": {}}
        await context.bot.send_message(chat_id, "🔎 সার্ভিস আইডি (একাধিক হলে কমা দিয়ে) বা নাম লিখুন।",
                                       reply_markup=cancel_kb())
    elif act == "price":
        if not st["sel"]:
            await context.bot.send_message(chat_id, "⚠️ আগে সার্ভিস বাছাই করুন।")
            return
        await show(("💰 <b>দাম কীভাবে দিবেন?</b>", M([
            [b("✍️ আইডি ধরে আলাদা দাম", "imp:mode:each")], [b("1️⃣ সবগুলোর একই দাম", "imp:mode:same")],
            [b("✖️ প্যানেল রেট × গুণক", "imp:mode:mult")], [b("‹ ফিরে যান", "imp:home")]])))
    elif act == "mode":
        mode = parts[2]
        context.user_data["flow"] = {"name": "adm_impprice", "step": mode, "data": {}}
        if mode == "each":
            ids = sorted(st["sel"], key=lambda k: (len(k), k))
            sample = "\n".join(f"{k}=" for k in ids[:50])
            msg = (f"নিচের লাইনগুলো কপি করে = এর পরে দাম লিখে পাঠান (প্রতি ১০০০)।\n<code>{sample}</code>\n"
                   "যেগুলোর দাম দিবেন শুধু সেগুলো আপলোড হবে।")
        elif mode == "same":
            msg = "সবগুলোর জন্য প্রতি ১০০০-এর দাম (৳) লিখুন।"
        else:
            msg = ("গুণক লিখুন। দাম = প্যানেল রেট × গুণক।\nরেট ডলারে হলে (ডলারের দাম + লাভ) দিন, যেমন 150।")
        await context.bot.send_message(chat_id, msg, reply_markup=cancel_kb())
    elif act == "go":
        prices = st.pop("pending", None)
        if prices:
            n = import_services(st["items"], prices)
            context.user_data.pop("imp", None)
            await show((f"✅ <b>{n}টি সার্ভিস আপলোড হয়েছে।</b>", admin_home()["reply_markup"]))
    elif act == "close":
        context.user_data.pop("imp", None)
        context.user_data.pop("flow", None)
        await show(("✖ আপলোড বন্ধ।", admin_home()["reply_markup"]))


async def flow_adm_autosync(update, context, flow):
    raw = update.message.text.strip().rstrip("%").replace(",", ".")
    try:
        pct = float(raw)
    except ValueError:
        await update.message.reply_text("⚠️ একটি সংখ্যা লিখুন, যেমন 50।", reply_markup=cancel_kb())
        return
    if not 0 <= pct <= 1000:
        await update.message.reply_text("⚠️ মার্কআপ ০ থেকে ১০০০%-এর মধ্যে হতে হবে।", reply_markup=cancel_kb())
        return
    context.user_data.pop("flow", None)
    await update.message.reply_text("⏳ প্যানেল থেকে সব সার্ভিস আনা হচ্ছে…")
    try:
        resp = await panel({"action": "services"})
    except httpx.HTTPError:
        resp = None
    items = parse_services(resp) if isinstance(resp, list) else {}
    if not items:
        await update.message.reply_text(card("অটো সিঙ্ক ব্যর্থ", "সার্ভিস আনা যায়নি। API URL ও Key দেখুন।", icon="❌"))
        return
    prices = ui.sync_prices(items, pct)
    cats = import_services(items, prices)
    set_setting("sync_markup", str(pct))
    await update.message.reply_text(card(
        "অটো সিঙ্ক সম্পন্ন",
        f"✅ <b>{len(prices)}</b>টি সার্ভিস যোগ/আপডেট হয়েছে ({cats}টি ক্যাটাগরি)।\n"
        f"মার্কআপ: <b>{fmt(pct)}%</b>",
        icon="⚡"), reply_markup=admin_home()["reply_markup"])


async def flow_adm_impsearch(update, context, flow):
    st = context.user_data.get("imp")
    text = update.message.text.strip().lower()
    if not st:
        context.user_data.pop("flow", None)
        return
    if re.fullmatch(r"[\d\s,#]+", text):
        found = [k for k in dict.fromkeys(re.findall(r"\d+", text)) if k in st["items"]]
    else:
        found = [k for k, x in st["items"].items() if text in x["name"].lower()][:80]
    if not found:
        await update.message.reply_text("⚠️ কিছু পাওয়া যায়নি। আবার লিখুন।", reply_markup=cancel_kb())
        return
    context.user_data.pop("flow", None)
    st.update(view="list", page=0, list=found)
    view = imp_view(st)
    await update.message.reply_text(view[0], reply_markup=view[1])


async def flow_adm_impprice(update, context, flow):
    st = context.user_data.get("imp")
    text = update.message.text.strip()
    if not st:
        context.user_data.pop("flow", None)
        return
    if flow["step"] == "each":
        prices = {k: v for k, v in parse_prices(text).items() if k in st["sel"]}
    else:
        try:
            num = float(text)
            assert 0 < num < 1e7
        except (ValueError, AssertionError):
            num = None
        prices = {k: num if flow["step"] == "same" else round(st["items"][k]["rate"] * num, 4)
                  for k in st["sel"]} if num else {}
    prices = {k: v for k, v in prices.items() if v > 0}
    if not prices:
        await update.message.reply_text("⚠️ সঠিক দাম পাওয়া যায়নি। আবার লিখুন।", reply_markup=cancel_kb())
        return
    context.user_data.pop("flow", None)
    st["pending"] = prices
    sample = "\n".join(f"{k} · {money(v)} · {h(st['items'][k]['name'][:40])}" for k, v in list(prices.items())[:5])
    await update.message.reply_text(f"<b>{len(prices)}টি আপলোড হবে</b>\n{sample}", reply_markup=M([
        [b("✅ আপলোড করুন", "imp:go"), b("‹ ফিরে যান", "imp:home")]]))


async def flow_adm_bulkprice(update, context, flow):
    prices = parse_prices(update.message.text)
    with closing(db()) as c:
        n = sum(c.execute("UPDATE services SET price=? WHERE CAST(panel_id AS TEXT)=?", (v, k)).rowcount
                for k, v in prices.items())
    context.user_data.pop("flow", None)
    await update.message.reply_text(f"✅ {n}টি সার্ভিসের দাম বদলেছে।", reply_markup=admin_home()["reply_markup"])


async def restart_bot(context, chat_id):
    updater.state.update(updating=True, restart=True)
    set_setting("updated_chat", str(chat_id))
    set_setting("waiting", ",".join(map(str, updater.state["waiting"])))
    await context.bot.send_message(chat_id, "⏳ <b>আপডেট হচ্ছে…</b>")
    await asyncio.sleep(4)
    set_setting("waiting", ",".join(map(str, updater.state["waiting"])))
    context.application.stop_running()


async def read_update_file(msg):
    """আপডেট ফাইল যাচাই করে (নাম, বাইট) দেয়। ভুল ধরন হলে None।"""
    name = msg.document.file_name or ""
    if not name.endswith((".py", ".zip")):
        await msg.reply_text("⚠️ শুধু .py বা .zip ফাইল দিন।")
        return None
    raw = bytes(await (await msg.document.get_file()).download_as_bytearray())
    return name, raw


async def deploy_update(context, chat_id, name, raw, note):
    """ফাইল বসিয়ে বট নিজে আপডেট হয়ে রিস্টার্ট করে। নতুন বট চালু হলে ইউজারদের নোটিশ যায়।"""
    updater.state["updating"] = True
    msg, done, err = await run_flow(context, chat_id, "update", "bn",
                                    work=asyncio.to_thread(updater.apply_update, name, raw))
    if err is not None:
        updater.state["updating"] = False
        log.error("update failed", exc_info=err)
        await context.bot.send_message(chat_id, ui.panel_card(
            "❌", "আপডেট বাতিল", f"আগের বটই চলছে।\n<code>{h(str(err)[-600:])}</code>", lang="bn"))
        return
    rid = add_release(name, note)
    await context.bot.send_message(chat_id, ui.panel_card(
        "✅", "আপডেট প্রয়োগ হয়েছে",
        f"✅ {len(done)}টি ফাইল যাচাই পাস করেছে।\nভার্সন <b>#{rid}</b> · বট রিস্টার্ট হচ্ছে…",
        lang="bn"))
    await restart_bot(context, chat_id)


async def flow_adm_update(update, context, flow):
    if flow["step"] != "note":
        await update.message.reply_text("▸ আপডেট ফাইল (.py বা .zip) পাঠান।", reply_markup=cancel_kb())
        return
    text = update.message.text.strip()
    note = None if text.lower() == "skip" else text[:1500]
    data = flow["data"]
    context.user_data.pop("flow", None)
    await deploy_update(context, update.message.chat.id, data["name"], data["raw"], note)


# ============================================================
# /update কমান্ড (অ্যাডমিন)
# ============================================================
async def cmd_update(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        return
    context.user_data["flow"] = {"name": "adm_update", "step": "file", "data": {}}
    keep = "স্থায়ী ডিস্ক ✅" if updater.HAS_DISK else "অটো ভল্ট (পিন করা বার্তা) ✅"
    await update.message.reply_text(
        card("বট আপডেট",
             "এখন নতুন <code>.py</code> বা <code>.zip</code> ফাইলটি পাঠান।\n"
             "ফাইল দেওয়ার পর নতুন ফিচারের একটি ছোট নোট লিখবেন (বা <code>skip</code>)।\n"
             "বট আপডেট হয়ে রিস্টার্ট হলে সব ইউজার নোটিশ পাবে।\n"
             f"ডাটা সুরক্ষা: {keep}", icon="🚀"),
        reply_markup=InlineKeyboardMarkup([[btn("↩️ মূল কোডে ফিরুন", "adm:rollback")],
                                           [btn("✖ বাতিল", "flowcancel")]]))


async def cmd_autoview(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        return
    context.user_data.pop("flow", None)
    text, kb = av_view(av_load())
    await update.message.reply_text(text, reply_markup=kb)


# ============================================================
# অটো ভিউ: অ্যাডমিন করা চ্যানেলে নতুন পোস্ট এলেই ভিউ অর্ডার
# ============================================================
def av_load():
    try:
        d = json.loads(get_setting("autoview") or "{}")
    except ValueError:
        d = {}
    d.setdefault("on", True)
    d.setdefault("service", "")
    d.setdefault("qty", 1000)
    d.setdefault("min", d["qty"])
    d.setdefault("max", d["qty"])
    d.setdefault("channels", {})
    return d


def av_save(d):
    set_setting("autoview", json.dumps(d, ensure_ascii=False))


def av_view(d):
    chans = "\n".join(f"• {h(t)} <code>{h(cid)}</code>" for cid, t in d["channels"].items()) or "— কোনো চ্যানেল নেই —"
    body = (f"অবস্থা: <b>{'🟢 চালু' if d['on'] else '🔴 বন্ধ'}</b>\n"
            f"প্যানেল সার্ভিস আইডি: <b>{h(d['service'] or 'সেট করা হয়নি')}</b>\n"
            f"প্রতি পোস্টে ভিউ (র‍্যান্ডম): <b>{d['min']}–{d['max']}</b>\n\n"
            f"📣 <b>চ্যানেল ({len(d['channels'])})</b>\n{chans}\n\n"
            "বটকে চ্যানেলের অ্যাডমিন বানালেই চ্যানেল নিজে যোগ হয়ে যায়।")
    kb = InlineKeyboardMarkup([
        [btn("🔴 বন্ধ করুন" if d["on"] else "🟢 চালু করুন", "adm:av:toggle")],
        [btn("🆔 সার্ভিস আইডি", "adm:av:svc"), btn("🔢 ভিউ সংখ্যা", "adm:av:qty")],
        [btn("➕ চ্যানেল যোগ", "adm:av:add"), btn("🗑 চ্যানেল সরান", "adm:av:rmlist")],
        [btn("‹ ফিরে যান", "adm:m:home")],
    ])
    return card("অটো ভিউ", body, icon="👁"), kb


async def autoview_route(q, context, data, chat_id):
    d = av_load()
    if data == "adm:av:toggle":
        d["on"] = not d["on"]
        av_save(d)
    elif data == "adm:av:svc":
        context.user_data["flow"] = {"name": "adm_avsvc", "step": "text", "data": {}}
        await context.bot.send_message(chat_id, "🆔 ভিউ সার্ভিসের <b>প্যানেল আইডি</b> লিখুন (শুধু সংখ্যা)।",
                                       reply_markup=cancel_kb())
        return
    elif data == "adm:av:qty":
        context.user_data["flow"] = {"name": "adm_avqty", "step": "text", "data": {}}
        await context.bot.send_message(chat_id, "🔢 প্রতি পোস্টে ভিউয়ের রেঞ্জ লিখুন, যেমন <code>1000-1200</code>।\nপ্রতিটি পোস্টে এই রেঞ্জের মধ্যে একটা র‍্যান্ডম সংখ্যা অর্ডার হবে।\n(একটা সংখ্যা লিখলে সবসময় সেটাই যাবে)",
                                       reply_markup=cancel_kb())
        return
    elif data == "adm:av:add":
        context.user_data["flow"] = {"name": "adm_avadd", "step": "text", "data": {}}
        await context.bot.send_message(chat_id, "➕ চ্যানেলের @username বা আইডি লিখুন।\n"
                                       "(বটকে আগে সেই চ্যানেলের অ্যাডমিন বানাতে হবে)", reply_markup=cancel_kb())
        return
    elif data == "adm:av:rmlist":
        rows = [[btn(f"🗑 {t[:30]}", f"adm:av:rm:{cid}")] for cid, t in d["channels"].items()]
        rows.append([btn("‹ ফিরে যান", "adm:av")])
        await context.bot.send_message(chat_id, "কোন চ্যানেল সরাবেন?", reply_markup=InlineKeyboardMarkup(rows))
        return
    elif data.startswith("adm:av:ok:"):
        cid = data[len("adm:av:ok:"):]
        try:
            ch = await context.bot.get_chat(int(cid))
            d["channels"][cid] = ch.title or ch.username or cid
        except Exception:
            d["channels"][cid] = cid
        av_save(d)
    elif data.startswith("adm:av:rm:"):
        d["channels"].pop(data[len("adm:av:rm:"):], None)
        av_save(d)
    text, kb = av_view(d)
    await context.bot.send_message(chat_id, text, reply_markup=kb)


async def flow_adm_avsvc(update, context, flow):
    t = update.message.text.strip()
    if not t.isdigit():
        await update.message.reply_text("⚠️ শুধু সংখ্যা লিখুন।", reply_markup=cancel_kb())
        return
    d = av_load()
    d["service"] = t
    av_save(d)
    context.user_data.pop("flow", None)
    text, kb = av_view(d)
    await update.message.reply_text(text, reply_markup=kb)


async def flow_adm_avqty(update, context, flow):
    nums = re.findall(r"\d+", update.message.text.translate(str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")))
    if len(nums) not in (1, 2) or min(map(int, nums)) < 1:
        await update.message.reply_text("⚠️ যেমন লিখুন: <code>1000-1200</code>", reply_markup=cancel_kb())
        return
    lo, hi = min(map(int, nums)), max(map(int, nums))
    d = av_load()
    d["min"], d["max"], d["qty"] = lo, hi, lo
    av_save(d)
    context.user_data.pop("flow", None)
    text, kb = av_view(d)
    await update.message.reply_text(text, reply_markup=kb)


async def flow_adm_avadd(update, context, flow):
    result = await _validate_bot_admin(update, context, normalize_channel_input(update.message.text))
    if not result:
        return
    chat, _value = result
    d = av_load()
    d["channels"][str(chat.id)] = chat.title or chat.username or str(chat.id)
    av_save(d)
    context.user_data.pop("flow", None)
    text, kb = av_view(d)
    await update.message.reply_text(text, reply_markup=kb)


def post_link(chat, message_id):
    if chat.username:
        return f"https://t.me/{chat.username}/{message_id}"
    return f"https://t.me/c/{str(chat.id).replace('-100', '', 1)}/{message_id}"


async def on_my_chat_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """অ্যাডমিন বটকে চ্যানেলের অ্যাডমিন বানালে চ্যানেল নিজে যোগ, সরালে বাদ।"""
    ev = update.my_chat_member
    if not ev or ev.chat.type != "channel":
        return
    d = av_load()
    cid = str(ev.chat.id)
    title = ev.chat.title or ev.chat.username or cid
    status = ev.new_chat_member.status
    if status == "administrator" and ev.from_user and is_admin_id(ev.from_user.id):
        d["channels"][cid] = title
        av_save(d)
        await notify_user(context, ADMIN_ID, card("অটো ভিউ চ্যানেল যোগ হয়েছে",
                          f"<b>{h(title)}</b>\n" + ("এখন থেকে নতুন পোস্টে ভিউ যাবে।" if d["service"] else "⚠️ এখনো সার্ভিস আইডি সেট নেই, /autoview থেকে সেট করুন।"), icon="👁"))
    elif status in ("left", "kicked") and cid in d["channels"]:
        d["channels"].pop(cid)
        av_save(d)
        await notify_user(context, ADMIN_ID, card("অটো ভিউ চ্যানেল বাদ", f"<b>{h(title)}</b>", icon="👁"))


async def on_channel_post(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.channel_post
    if not msg:
        return
    d = av_load()
    cid = str(msg.chat.id)
    warned = context.bot_data.setdefault("av_warned", set())
    if cid not in d["channels"]:
        if cid not in warned:  # বট আগে থেকেই অ্যাডমিন ছিল: অ্যাডমিনকে এক ট্যাপে যোগ করার সুযোগ
            warned.add(cid)
            await context.bot.send_message(
                ADMIN_ID, card("নতুন চ্যানেলে পোস্ট", f"<b>{h(msg.chat.title or cid)}</b> চ্যানেলে বট অ্যাডমিন আছে কিন্তু অটো ভিউ-তে যোগ করা নেই।", icon="👁"),
                reply_markup=InlineKeyboardMarkup([[btn("✅ অটো ভিউ-তে যোগ করুন", f"adm:av:ok:{cid}")]]))
        return
    if not d["on"]:
        return
    if not d["service"]:
        if "svc" not in warned:
            warned.add("svc")
            await notify_user(context, ADMIN_ID, card("অটো ভিউ সেটআপ বাকি",
                              "প্যানেল সার্ভিস আইডি সেট করা নেই, তাই ভিউ যায়নি। /autoview থেকে সেট করুন।", icon="⚠️"))
        return
    if msg.media_group_id:  # অ্যালবামে একবারই অর্ডার
        seen = context.bot_data.setdefault("av_groups", {})
        key = (cid, msg.media_group_id)
        if key in seen:
            return
        seen[key] = time.time()
        if len(seen) > 300:
            for k in sorted(seen, key=seen.get)[:150]:
                seen.pop(k, None)
    link = post_link(msg.chat, msg.message_id)
    qty = random.randint(min(d["min"], d["max"]), max(d["min"], d["max"]))
    params = {"action": "add", "service": d["service"], "link": link, "quantity": qty}
    resp = {}
    for _ in range(2):
        try:
            resp = await panel(params)
        except httpx.HTTPError as e:
            resp = {"error": str(e)}
        if isinstance(resp, dict) and "order" in resp:
            break
        await asyncio.sleep(3)
    title = h(msg.chat.title or cid)
    if isinstance(resp, dict) and "order" in resp:
        await notify_user(context, ADMIN_ID, f"👁 <b>{title}</b>: {qty} ভিউ অর্ডার হয়েছে · "
                                             f"প্যানেল #{h(resp['order'])}\n{h(link)}")
    else:
        log.error("autoview failed: %s", resp)
        await notify_user(context, ADMIN_ID, card("অটো ভিউ ব্যর্থ", f"{title}\n{h(link)}\nকারণ: {h(resp)}", icon="⚠️"))


async def flow_adm_allow(update, context, flow):
    names = [n for n in re.split(r"[\s,]+", update.message.text.strip()) if n]
    if not names:
        await update.message.reply_text("⚠️ ইউজারনেম লিখুন।", reply_markup=cancel_kb())
        return
    context.user_data.pop("flow", None)
    if flow["data"]["mode"] == "add":
        added, invalid = allow_usernames(names)
        body = f"✅ <b>{added}</b> জন নতুন অনুমোদন পেয়েছে।"
        if invalid:
            body += f"\n⚠️ {invalid}টি নাম সঠিক ছিল না (৫-৩২ অক্ষর, অক্ষর দিয়ে শুরু)।"
    else:
        body = f"✅ <b>{disallow_usernames(names)}</b> জনের অনুমতি সরানো হয়েছে।"
    await update.message.reply_text(card("অ্যাক্সেস আপডেট", body, icon="🔐"),
                                    reply_markup=admin_section("access")[1])


def release_body(rel, lang):
    note = h(rel["note"]) if rel["note"] else tr(lang, "rel_no_note")
    return (f"🏷 {tr(lang, 'rel_version')}: <b>#{rel['id']}</b>\n"
            f"🕒 {h(fmt_time(rel['created']))}\n\n{note}")


def release_text(rel, lang):
    return ui.release_card(rel["id"], fmt_time(rel["created"]), rel["note"], lang)


async def announce_releases(bot):
    """বট নতুন ভার্সনে চালু হওয়ার পর প্রতিটি নতুন আপডেট একবার প্রাপকদের জানায়।"""
    await asyncio.sleep(8)
    for rel in unannounced_releases():
        sent = 0
        for uid in audience_ids():
            lang = L(uid)
            markup = InlineKeyboardMarkup([[btn(tr(lang, "btn_rel"), f"rel:ack:{rel['id']}")]])
            try:
                await bot.send_message(uid, release_text(rel, lang), reply_markup=markup)
                sent += 1
            except Exception as e:
                log.info("release notice skipped %s: %s", uid, e)
            await asyncio.sleep(0.06)
        mark_announced(rel["id"])
        await bot.send_message(ADMIN_ID, card(
            "আপডেট নোটিশ পাঠানো হয়েছে", f"ভার্সন <b>#{rel['id']}</b> · <b>{sent}</b> জনের কাছে গেছে।", icon="📣"))


async def send_done(app, row, final, lang):
    """অর্ডার শেষ হলে ক্রেতাকে বিজ্ঞপ্তি, সাথে বিস্তারিত ও আবার অর্ডারের বাটন।"""
    text = tr(lang, f"done_{final}", no=h(order_label(row)), name=h(row["service_name"]))
    markup = InlineKeyboardMarkup([
        [btn(tr(lang, "btn_report"), f"report:{row['id']}"), btn(tr(lang, "btn_again"), f"again:{row['id']}")],
        [btn(tr(lang, "btn_menu"), "home")],
    ])
    try:
        await app.bot.send_message(row["user_id"], text, reply_markup=markup)
    except Exception as e:
        log.warning("order notice to %s failed: %s", row["user_id"], e)


async def flow_search(update, context, flow):
    lang = L(update.effective_user.id)
    text = update.message.text.strip().lower()
    cats = {c["name"] for c in list_categories()}
    found = [s for s in list_services() if s["platform"] in cats and text in service_title(s).lower()][:10]
    if not found:
        await update.message.reply_text(tr(lang, "search_none"), reply_markup=cancel_kb(lang))
        return
    context.user_data.pop("flow", None)
    lines = "\n".join(f"{i}. {h(service_title(s))} — <b>{money(s['price'])}</b>" for i, s in enumerate(found, 1))
    kb = [[btn(f"{i}. {s['name']}", f"svc:{s['key']}")] for i, s in enumerate(found, 1)]
    await update.message.reply_text(lines, reply_markup=InlineKeyboardMarkup(kb + [[btn(tr(lang, "btn_menu"), "home")]]))


FLOW_HANDLERS = {
    "adm_cast": flow_adm_cast,
    "adm_support": flow_adm_support,
    "search": flow_search,
    "adm_impsearch": flow_adm_impsearch,
    "adm_impprice": flow_adm_impprice,
    "adm_bulkprice": flow_adm_bulkprice,
    "redeem": flow_redeem,
    "order": flow_order,
    "adm_adjust": flow_adm_adjust,
    "adm_ban": flow_adm_ban,
    "adm_dm": flow_adm_dm,
    "adm_autosync": flow_adm_autosync,
    "adm_unban": flow_adm_unban,
    "adm_userinfo": flow_adm_userinfo,
    "adm_orderfind": flow_adm_orderfind,
    "adm_codenew": flow_adm_codenew,
    "adm_codedel": flow_adm_codedel,
    "adm_newcat": flow_adm_newcat,
    "adm_catrefill": flow_adm_catrefill,
    "adm_svcadd": flow_adm_svcadd,
    "adm_svcprice": flow_adm_svcprice,
    "adm_loadanim": flow_adm_loadanim,
    "adm_chset": flow_adm_chset,
    "adm_join": flow_adm_join,
    "adm_ordset": flow_adm_ordset,
    "adm_general": flow_adm_general,
    "adm_allow": flow_adm_allow,
    "adm_update": flow_adm_update,
    "adm_avsvc": flow_adm_avsvc,
    "adm_avqty": flow_adm_avqty,
    "adm_avadd": flow_adm_avadd,
}


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    flow = context.user_data.get("flow")
    if not flow:
        return
    if flow["name"].startswith("adm_") and not is_admin(update):
        context.user_data.pop("flow", None)
        return
    handler = FLOW_HANDLERS.get(flow["name"])
    if not handler:
        context.user_data.pop("flow", None)
        return
    await handler(update, context, flow)


async def on_media(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        return
    msg = update.message
    if msg.document and (msg.caption or "").strip().lower() == "restore":
        await restore_from_backup(msg, context)
        return
    flow = context.user_data.get("flow")
    caption = (msg.caption or "").strip().lower()
    if msg.document and caption.startswith("update"):
        context.user_data.pop("flow", None)
        got = await read_update_file(msg)
        if got:
            note = (msg.caption or "").strip()[6:].strip(" :-\n") or None
            await deploy_update(context, msg.chat.id, got[0], got[1], note)
        return
    if msg.document and flow and flow["name"] == "adm_update" and flow["step"] == "file":
        got = await read_update_file(msg)
        if got:
            flow["data"] = {"name": got[0], "raw": got[1]}
            flow["step"] = "note"
            await msg.reply_text(card("আপডেটের নোট",
                                      "ইউজারদের দেখানোর জন্য ছোট একটি বিবরণ লিখুন।\nনা চাইলে <code>skip</code> লিখুন।",
                                      icon="📝"), reply_markup=cancel_kb())
        return
    if not flow:
        return
    name = flow["name"]

    if name == "adm_loadanim" and (msg.animation or msg.video):
        if msg.animation:
            set_setting("loading_anim", msg.animation.file_id)
            set_setting("loading_kind", "animation")
        else:
            set_setting("loading_anim", msg.video.file_id)
            set_setting("loading_kind", "video")
        context.user_data.pop("flow", None)
        await msg.reply_text(card("GIF সেট হয়েছে", "অর্ডার ও রিফিলের সময় এটি দেখাবে।", icon="🎞"),
                             reply_markup=admin_home()["reply_markup"])

    elif name == "adm_svcphoto" and msg.photo:
        set_service_photo(flow["data"]["key"], msg.photo[-1].file_id)
        context.user_data.pop("flow", None)
        srv = get_service(flow["data"]["key"])
        await msg.reply_text(card("ছবি সেট হয়েছে", f"<b>{h(service_title(srv))}</b>", icon="🖼"),
                             reply_markup=admin_home()["reply_markup"])

    elif name == "adm_imgset" and msg.photo:
        scope = flow["data"]["scope"]
        if scope.startswith("cat:"):
            set_setting(logo_key(scope[4:]), msg.photo[-1].file_id)
        elif scope.startswith("svc:"):
            set_service_photo(scope[4:], msg.photo[-1].file_id)
        else:
            set_image(scope, msg.photo[-1].file_id)
        context.user_data.pop("flow", None)
        await msg.reply_text(card("ছবি সেট হয়েছে", h(scope_label(scope)), icon="🖼"),
                             reply_markup=InlineKeyboardMarkup([[btn("‹ ফিরে যান", f"scr:{scope}")]]))

    elif name == "adm_voiceset" and (msg.voice or msg.audio):
        scope = flow["data"]["scope"]
        if msg.voice:
            set_voice_media(scope, "voice", msg.voice.file_id)
        else:
            set_voice_media(scope, "audio", msg.audio.file_id)
        context.user_data.pop("flow", None)
        await msg.reply_text(card("ভয়েস সেট হয়েছে", h(scope_label(scope)), icon="🎙"),
                             reply_markup=InlineKeyboardMarkup([[btn("‹ ফিরে যান", f"scr:{scope}")]]))

    elif name == "adm_catlogo" and msg.photo:
        set_setting(logo_key(flow["data"]["cat"]), msg.photo[-1].file_id)
        context.user_data.pop("flow", None)
        await msg.reply_text(card("লোগো বদলানো হয়েছে", f"<b>{h(flow['data']['cat'])}</b>", icon="🖼"),
                             reply_markup=admin_home()["reply_markup"])

    elif name == "adm_svcadd" and flow["step"] == "photo" and msg.photo:
        await finish_svcadd(msg, context, flow["data"], msg.photo[-1].file_id)

    else:
        await msg.reply_text(card("ফাইল মিলছে না", "এই ধাপে এই ধরনের ফাইল প্রয়োজন নেই।", icon="⚠️"),
                             reply_markup=cancel_kb())


# ============================================================
# Startup
# ============================================================
PUBLIC_COMMANDS = [BotCommand("start", "মেনু খুলুন · Open menu")]
ADMIN_COMMANDS = [
    BotCommand("start", "মেনু খুলুন"),
    BotCommand("admin", "অ্যাডমিন প্যানেল"),
    BotCommand("update", "বট আপডেট করুন"),
    BotCommand("autoview", "অটো ভিউ সেটিং"),
]


async def check_orders(app):
    """শেষ হওয়া অর্ডারের খবর নিজে থেকে জানায়। টাকা ফেরত অ্যাডমিন ঠিক করেন।"""
    since = get_setting("notify_since")
    if not since:
        since = now_dt().isoformat()
        set_setting("notify_since", since)
    with closing(db()) as c:
        rows = c.execute("SELECT * FROM orders WHERE status='placed' AND final IS NULL AND panel_order IS NOT NULL "
                         "AND created >= ? ORDER BY COALESCE(checked, '') LIMIT 20", (since,)).fetchall()
    for row in rows:
        try:
            r = await panel({"action": "status", "order": row["panel_order"]})
        except httpx.HTTPError:
            continue
        state = str(r.get("status", "")).lower() if isinstance(r, dict) else ""
        final = state if state in ("completed", "partial", "canceled") else None
        with closing(db()) as c:
            c.execute("UPDATE orders SET final=?, checked=? WHERE id=?", (final, now_dt().isoformat(), row["id"]))
        if final:
            lang = L(row["user_id"])
            await send_done(app, row, final, lang)
            if final != "completed":
                await notify_user(app, ADMIN_ID, f"⚠️ অর্ডার <code>{h(order_label(row))}</code> (প্যানেল "
                                  f"{h(row['panel_order'])}): {final} · ইউজার <code>{row['user_id']}</code> · "
                                  f"{money(row['cost'])}\nপ্রয়োজন হলে টাকা ফেরত দিন।")


async def notify_loop(app):
    while True:
        await asyncio.sleep(120)
        try:
            await check_orders(app)
        except Exception:
            log.exception("order check failed")


async def post_init(app: Application):
    await app.bot.set_my_commands(PUBLIC_COMMANDS)
    await app.bot.set_my_commands(ADMIN_COMMANDS, scope=BotCommandScopeChat(chat_id=ADMIN_ID))
    await updater.recover(app.bot)
    done = get_setting("updated_chat")
    if os.environ.get("ROLLED_BACK"):
        await app.bot.send_message(ADMIN_ID, "⚠️ নতুন আপডেট চলেনি, মূল কোডে ফিরে গেছে।")
    elif done:
        await app.bot.send_message(int(done), "✅ <b>আপডেট সম্পন্ন হয়েছে!</b>")
    if done:
        set_setting("updated_chat", "")
        for uid in filter(None, (get_setting("waiting") or "").split(",")):
            await notify_user(app, int(uid), "✅ আপডেট শেষ। /start চাপুন।\nUpdate complete.")
    app.bot_data["vault"] = asyncio.create_task(updater.loop(app.bot))
    app.bot_data["notify"] = asyncio.create_task(notify_loop(app))
    app.bot_data["announce"] = asyncio.create_task(announce_releases(app.bot))


async def post_stop(app: Application):
    app.bot_data["vault"].cancel()
    app.bot_data["notify"].cancel()
    await updater.sync(app.bot)


async def restore_from_backup(msg, context):
    """অ্যাডমিন .db ফাইল পাঠালে ও ক্যাপশনে restore লিখলে ডাটাবেস ফিরে আসে।
    বদলানোর আগে বর্তমান ডাটাবেসের একটি সেফটি কপি রাখা হয়, ভুল ফাইল দিলেও ডাটা হারায় না।"""
    doc = msg.document
    if not (doc.file_name or "").lower().endswith(".db"):
        await msg.reply_text(card("ফাইল মিলছে না", "রিস্টোরের জন্য .db ব্যাকআপ ফাইল দিন।", icon="⚠️"))
        return
    tmp = DB_PATH + ".restore"
    tg_file = await doc.get_file()
    await tg_file.download_to_drive(tmp)
    ok = False
    try:
        con = sqlite3.connect(tmp)
        try:
            ok = (con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                  and con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='users'")
                  .fetchone() is not None)
        finally:
            con.close()
    except Exception:
        ok = False
    if not ok:
        os.remove(tmp)
        await msg.reply_text(card("ব্যাকআপ বৈধ নয়", "ফাইলটি এই বটের ডাটাবেস নয়, অথবা নষ্ট। বর্তমান ডাটা যেমন ছিল তেমনই আছে।",
                                  icon="❌"))
        return
    safety = DB_PATH + ".before-restore"
    try:
        if os.path.exists(DB_PATH):
            shutil.copy2(DB_PATH, safety)
    except OSError as e:
        log.warning("safety copy failed: %s", e)
    os.replace(tmp, DB_PATH)
    init_db()  # পুরোনো ব্যাকআপে নতুন টেবিল না থাকলে যোগ হয়ে যায়
    _member_cache.clear()
    with closing(db()) as c:
        users = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        orders = c.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
        services = c.execute("SELECT COUNT(*) FROM services").fetchone()[0]
    await msg.reply_text(ui.restore_card(users, orders, services, "bn"))


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE):
    log.error("Unhandled error", exc_info=context.error)


def main():
    init_db()
    start_keepalive()
    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .defaults(Defaults(parse_mode=ParseMode.HTML))
        .post_init(post_init)
        .post_stop(post_stop)
        .build()
    )

    app.add_handler(TypeHandler(Update, gate), group=-1)
    # চ্যানেল পোস্ট ও বট-অ্যাডমিন ইভেন্ট (অবশ্যই অন্য মেসেজ হ্যান্ডলারের আগে)
    app.add_handler(MessageHandler(filters.UpdateType.CHANNEL_POSTS, on_channel_post))
    app.add_handler(ChatMemberHandler(on_my_chat_member, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("admin", cmd_admin))
    app.add_handler(CommandHandler("update", cmd_update))
    app.add_handler(CommandHandler("autoview", cmd_autoview))
    app.add_handler(MessageHandler(filters.Regex(r"(?i)^[#/]user\b"), cmd_users_regex))
    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_handler(MessageHandler(filters.PHOTO | filters.ANIMATION | filters.VIDEO
                                   | filters.VOICE | filters.AUDIO | filters.Document.ALL, on_media))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.add_error_handler(on_error)

    app.run_polling(allowed_updates=Update.ALL_TYPES)
    if updater.state["restart"]:
        sys.exit(42)


if __name__ == "__main__":
    main()
