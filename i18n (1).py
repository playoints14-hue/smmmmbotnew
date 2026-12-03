"""বাংলা ও ইংরেজি লেখা। tr(ভাষা, কী, **মান)।"""

BN = {
    # ---- বাটন ----
    "btn_new": "🛒 নতুন অর্ডার", "btn_balance": "💎 ওয়ালেট", "btn_deposit": "💳 টাকা যোগ",
    "btn_orders": "📦 আমার অর্ডার", "btn_redeem": "🎁 রিডিম", "btn_favs": "⭐ পছন্দের তালিকা",
    "btn_search": "🔎 সার্ভিস খুঁজুন", "btn_language": "⚙️ সেটিং", "btn_menu": "🏠 মেনু",
    "btn_back": "‹ ফিরে যান", "btn_cancel": "✖ বাতিল", "btn_confirm": "✅ নিশ্চিত করুন", "btn_decline": "✖ বাতিল",
    "btn_again": "🔁 আবার এই অর্ডার", "btn_report": "📝 বিস্তারিত", "btn_refill": "🔄 রিফিল করুন",
    "btn_live": "📡 লাইভ স্ট্যাটাস", "btn_normal": "▶️ সাধারণ", "btn_copy_link": "📋 লিংক কপি",
    "btn_copy_id": "📋 আমার আইডি কপি", "btn_copy_support": "📋 সাপোর্ট কপি", "btn_support": "☎️ সাপোর্টে যান",
    "btn_joined": "✅ জয়েন করেছি", "btn_lang_bn": "🇧🇩 বাংলা", "btn_lang_en": "🇬🇧 English",
    "btn_voice_on": "🔊 ভয়েস চালু", "btn_voice_off": "🔇 ভয়েস বন্ধ", "btn_rel": "🚀 আপডেট নিন",
    "fav_add": "⭐ পছন্দে যোগ করুন", "fav_del": "★ পছন্দ থেকে সরান",
    # ---- সাধারণ ----
    "load_prep": "প্রস্তুত হচ্ছে", "load_code": "কোড যাচাই হচ্ছে", "load_refill": "রিফিল পাঠানো হচ্ছে",
    "err_title": "কিছু একটা ভুল হয়েছে", "err_body": "একটু পরে আবার চেষ্টা করুন। সমস্যা থাকলে সাপোর্টে জানান।",
    "cancelled_title": "বাতিল", "cancelled_body": "কাজটি বাতিল করা হয়েছে।",
    "use_buttons": "▸ নিচের বাটন ব্যবহার করুন।", "numbers_only": "⚠️ শুধু সংখ্যা লিখুন।",
    "unlimited": "সীমাহীন", "stale_title": "সময় পেরিয়ে গেছে", "stale_body": "অর্ডারটি আবার শুরু করুন।",
    "choose_first_title": "আগে সার্ভিস বাছুন", "choose_first_body": "নতুন অর্ডার থেকে একটি সার্ভিস বেছে নিন।",
    # ---- ব্যান / জয়েন / ভাষা ----
    "banned_perm": "🚫 আপনার অ্যাকাউন্টটি স্থায়ীভাবে ব্যান করা হয়েছে।\nYour account is permanently banned.",
    "banned_until": "🚫 আপনি সাময়িক ব্যান আছেন। শেষ হবে: {until}",
    "notify_ban_days": "🚫 আপনাকে {days} দিনের জন্য ব্যান করা হয়েছে।",
    "notify_unban": "✅ আপনার ব্যান তুলে নেওয়া হয়েছে। /start চাপুন।",
    "notify_added": "💰 আপনার ওয়ালেটে {amt} যোগ হয়েছে। নতুন ব্যালেন্স: {bal}",
    "notify_cut": "➖ আপনার ওয়ালেট থেকে {amt} কাটা হয়েছে। নতুন ব্যালেন্স: {bal}",
    "join_title": "জয়েন প্রয়োজন", "join_body": "বট ব্যবহার করতে আগে আমাদের চ্যানেলে জয়েন করুন, তারপর নিচের বাটন চাপুন।",
    "join_alert": "আগে চ্যানেলে জয়েন করুন",
    "lang_title": "ভাষা বেছে নিন", "lang_body": "আপনার পছন্দের ভাষা বেছে নিন।",
    "voice_title": "ভয়েস বার্তা", "voice_body": "প্রতিটি স্ক্রিনে ভয়েস গাইড শুনতে চান?",
    "voice_now_on": "🔊 ভয়েস এখন চালু আছে।", "voice_now_off": "🔇 ভয়েস এখন বন্ধ আছে।",
    "settings_title": "সেটিং", "settings_body": "ভাষা ও ভয়েস এখান থেকে বদলান।",
    # ---- শপ ----
    "shop_body": "একটি ক্যাটাগরি বেছে নিন।", "cat_hint": "একটি সার্ভিস বেছে নিন।",
    "cat_empty_title": "ক্যাটাগরি খালি", "cat_empty_body": "<b>{name}</b>-এ এখনো কোনো সার্ভিস নেই।",
    "svc_info": "💰 মূল্য: {price} / ১০০০\n📏 সীমা: {min} – {max}",
    "svc_gone_title": "সার্ভিস নেই", "svc_gone_body": "এই সার্ভিসটি এখন চালু নেই।",
    "step1_hint": "ধাপ ১/৩ · লিংক পাঠান", "step2_hint": "ধাপ ২/৩ · পরিমাণ দিন", "step3_hint": "ধাপ ৩/৩ · নিশ্চিত করুন",
    "link_invalid": "⚠️ লিংকটি সঠিক নয়। সঠিক লিংক পাঠান।",
    "qty_title": "পরিমাণ", "qty_body_min": "সর্বনিম্ন: <b>{min}</b>। সংখ্যা লিখুন বা বাটন চাপুন।",
    "qty_body_minmax": "সর্বনিম্ন: <b>{min}</b> · সর্বোচ্চ: <b>{max}</b>। সংখ্যা লিখুন বা বাটন চাপুন।",
    "qty_range": "⚠️ পরিমাণ {min} থেকে {max}-এর মধ্যে হতে হবে।", "qty_range_min": "⚠️ পরিমাণ কমপক্ষে {min} হতে হবে।",
    "drip_ask": "কীভাবে অর্ডার করবেন?", "drip_runs": "কয়বার চালাবেন? (সংখ্যা লিখুন বা বাটন চাপুন)",
    "drip_interval": "প্রতি কত মিনিট পর পর? (সংখ্যা লিখুন বা বাটন চাপুন)",
    "drip_range": "⚠️ {min} থেকে {max}-এর মধ্যে সংখ্যা দিন।",
    "drip_info": "💧 ড্রিপ-ফিড: <b>{runs}</b> বার · প্রতি <b>{every}</b> মিনিটে · মোট <b>{total}</b>",
    "summary_title": "অর্ডার সারাংশ",
    "summary_body": "📂 ক্যাটাগরি: <b>{cat}</b>\n🛍 সার্ভিস: <b>{svc}</b>\n🔗 লিংক: {link}\n📊 পরিমাণ: <b>{qty}</b>\n"
                    "💵 মূল্য: <b>{cost}</b>\n💰 বর্তমান ব্যালেন্স: {bal}\n📉 অর্ডারের পর: {after}",
    "low_balance_note": "\n\n⚠️ ব্যালেন্স কম। আগে টাকা যোগ করুন।",
    "low_balance_title": "ব্যালেন্স কম", "low_balance_body": "অর্ডারের জন্য যথেষ্ট ব্যালেন্স নেই। টাকা যোগ করুন।",
    "order_fail_title": "অর্ডার হয়নি", "order_fail_body": "প্যানেলে অর্ডার যায়নি। আপনার টাকা ফেরত দেওয়া হয়েছে।",
    "order_saved_title": "অর্ডার গৃহীত", "order_saved_body": "অর্ডার প্যানেলে গেছে। রেকর্ড দেখাতে একটু দেরি হতে পারে।",
    "order_forbidden_title": "অনুমতি নেই", "order_forbidden_body": "এই অর্ডারটি আপনার নয়।",
    # ---- পছন্দ / খোঁজ ----
    "fav_on": "⭐ পছন্দের তালিকায় যোগ হয়েছে।", "fav_off": "পছন্দের তালিকা থেকে সরানো হয়েছে।",
    "favs_head": "⭐ আপনার পছন্দের সার্ভিস:", "favs_empty": "⭐ এখনো কিছু পছন্দ করেননি।",
    "search_ask": "🔎 সার্ভিসের নাম লিখুন।", "search_none": "⚠️ কিছু পাওয়া যায়নি। অন্য নাম লিখুন।",
    # ---- অর্ডার তালিকা / রিপোর্ট ----
    "orders_title": "আমার অর্ডার", "orders_empty": "এখনো কোনো অর্ডার নেই।",
    "report_title": "অর্ডার {no}",
    "report_body": "🛍 সার্ভিস: <b>{svc}</b>\n📊 পরিমাণ: {qty}\n💵 মূল্য: {cost}\n🕒 সময়: {time}\n🔄 রিফিল: {refill}",
    "refill_done": "রিফিল দেওয়া হয়েছে (#{rid})", "refill_active": "রিফিল চালু ({days} দিন)", "refill_none": "রিফিল নেই",
    "refill_timer": "⏳ রিফিল শেষ হবে: {date}",
    "refill_unavailable_title": "রিফিল নেই", "refill_unavailable_body": "এই অর্ডারে এখন রিফিল দেওয়া যাবে না।",
    "refill_ok_title": "রিফিল পাঠানো হয়েছে", "refill_ok_body": "অর্ডার <code>{no}</code> · রিফিল আইডি <code>{rid}</code>",
    "refill_fail_title": "রিফিল হয়নি", "refill_fail_body": "একটু পরে আবার চেষ্টা করুন।",
    "live_body": "📡 অর্ডার <code>{no}</code>\nস্ট্যাটাস: <b>{st}</b>\n{bar}\nশুরুর সংখ্যা: {start}\nবাকি: {left}",
    "live_fail": "⚠️ এখন স্ট্যাটাস আনা যাচ্ছে না। একটু পরে চেষ্টা করুন।",
    "done_completed": "✅ আপনার অর্ডার <code>{no}</code> ({name}) সম্পন্ন হয়েছে।",
    "done_partial": "⚠️ আপনার অর্ডার <code>{no}</code> ({name}) আংশিক সম্পন্ন হয়েছে।",
    "done_canceled": "❌ আপনার অর্ডার <code>{no}</code> ({name}) বাতিল হয়েছে। সাপোর্টে জানান।",
    # ---- ওয়ালেট / রিডিম ----
    "contact_support": "সাপোর্টে যোগাযোগ করুন: @{sup}", "contact_none": "সাপোর্টের ইউজারনেম এখনো সেট করা হয়নি।",
    "redeem_title": "রিডিম কোড", "redeem_prompt": "আপনার রিডিম কোডটি লিখুন।",
    "redeem_ok_title": "অভিনন্দন!", "redeem_ok_body": "আপনার ওয়ালেটে {amt} যোগ হয়েছে।",
    "redeem_used_title": "আগেই ব্যবহার হয়েছে", "redeem_used_body": "এই কোড আপনি আগেই ব্যবহার করেছেন।",
    "redeem_expired_title": "কোড শেষ", "redeem_expired_body": "এই কোডের ব্যবহার সীমা শেষ।",
    "redeem_bad_title": "ভুল কোড", "redeem_bad_body": "কোডটি সঠিক নয় বা বন্ধ।",
    # ---- আপডেট নোটিশ ----
    "rel_title": "নতুন আপডেট", "rel_none": "এখনো কোনো আপডেট নেই।", "rel_version": "ভার্সন", "rel_no_note": "কোনো বিবরণ দেওয়া হয়নি।",
    # ---- চ্যানেল পোস্ট ----
    "ch_new_order": "🛒 <b>নতুন অর্ডার</b>", "ch_order_no": "🧾 অর্ডার", "ch_buyer": "👤 ক্রেতা", "ch_category": "📂 ক্যাটাগরি",
    "ch_service": "🛍 সার্ভিস", "ch_link": "🔗 লিংক", "ch_link_hidden": "🔒 গোপন", "ch_qty": "📊 পরিমাণ",
    "ch_cost": "💵 মূল্য", "ch_time": "🕒 সময়",
    # ---- স্ট্যাটাস ----
    "st_active": "✅ সক্রিয়", "st_banned_perm": "🚫 স্থায়ী ব্যান", "st_banned_temp": "⏳ সাময়িক ব্যান",
}

EN = {
    "btn_new": "🛒 New order", "btn_balance": "💎 Wallet", "btn_deposit": "💳 Add funds",
    "btn_orders": "📦 My orders", "btn_redeem": "🎁 Redeem", "btn_favs": "⭐ Favorites",
    "btn_search": "🔎 Find service", "btn_language": "⚙️ Settings", "btn_menu": "🏠 Menu",
    "btn_back": "‹ Back", "btn_cancel": "✖ Cancel", "btn_confirm": "✅ Confirm", "btn_decline": "✖ Cancel",
    "btn_again": "🔁 Order again", "btn_report": "📝 Details", "btn_refill": "🔄 Refill",
    "btn_live": "📡 Live status", "btn_normal": "▶️ Normal", "btn_copy_link": "📋 Copy link",
    "btn_copy_id": "📋 Copy my ID", "btn_copy_support": "📋 Copy support", "btn_support": "☎️ Open support",
    "btn_joined": "✅ I joined", "btn_lang_bn": "🇧🇩 বাংলা", "btn_lang_en": "🇬🇧 English",
    "btn_voice_on": "🔊 Voice on", "btn_voice_off": "🔇 Voice off", "btn_rel": "🚀 Update now",
    "fav_add": "⭐ Add to favorites", "fav_del": "★ Remove favorite",
    "load_prep": "Getting ready", "load_code": "Checking code", "load_refill": "Sending refill",
    "err_title": "Something went wrong", "err_body": "Please try again shortly. Contact support if it continues.",
    "cancelled_title": "Cancelled", "cancelled_body": "The action was cancelled.",
    "use_buttons": "▸ Please use the buttons below.", "numbers_only": "⚠️ Numbers only, please.",
    "unlimited": "Unlimited", "stale_title": "Session expired", "stale_body": "Please start the order again.",
    "choose_first_title": "Pick a service first", "choose_first_body": "Choose a service from New order.",
    "banned_perm": "🚫 Your account is permanently banned.",
    "banned_until": "🚫 You are temporarily banned. Ends: {until}",
    "notify_ban_days": "🚫 You have been banned for {days} day(s).",
    "notify_unban": "✅ Your ban has been lifted. Press /start.",
    "notify_added": "💰 {amt} was added to your wallet. New balance: {bal}",
    "notify_cut": "➖ {amt} was deducted from your wallet. New balance: {bal}",
    "join_title": "Join required", "join_body": "Join our channel first to use the bot, then press the button below.",
    "join_alert": "Join the channel first",
    "lang_title": "Choose language", "lang_body": "Pick your preferred language.",
    "voice_title": "Voice messages", "voice_body": "Do you want voice guidance on every screen?",
    "voice_now_on": "🔊 Voice is on.", "voice_now_off": "🔇 Voice is off.",
    "settings_title": "Settings", "settings_body": "Change language and voice here.",
    "shop_body": "Choose a category.", "cat_hint": "Choose a service.",
    "cat_empty_title": "Empty category", "cat_empty_body": "<b>{name}</b> has no services yet.",
    "svc_info": "💰 Price: {price} / 1000\n📏 Limit: {min} – {max}",
    "svc_gone_title": "Service unavailable", "svc_gone_body": "This service is not available right now.",
    "step1_hint": "Step 1/3 · Send the link", "step2_hint": "Step 2/3 · Enter quantity", "step3_hint": "Step 3/3 · Confirm",
    "link_invalid": "⚠️ That link is not valid. Please send a correct link.",
    "qty_title": "Quantity", "qty_body_min": "Minimum: <b>{min}</b>. Type a number or tap a button.",
    "qty_body_minmax": "Minimum: <b>{min}</b> · Maximum: <b>{max}</b>. Type a number or tap a button.",
    "qty_range": "⚠️ Quantity must be between {min} and {max}.", "qty_range_min": "⚠️ Quantity must be at least {min}.",
    "drip_ask": "How do you want to order?", "drip_runs": "How many runs? (type a number or tap)",
    "drip_interval": "Every how many minutes? (type a number or tap)",
    "drip_range": "⚠️ Enter a number between {min} and {max}.",
    "drip_info": "💧 Drip-feed: <b>{runs}</b> runs · every <b>{every}</b> min · total <b>{total}</b>",
    "summary_title": "Order summary",
    "summary_body": "📂 Category: <b>{cat}</b>\n🛍 Service: <b>{svc}</b>\n🔗 Link: {link}\n📊 Quantity: <b>{qty}</b>\n"
                    "💵 Cost: <b>{cost}</b>\n💰 Balance: {bal}\n📉 After order: {after}",
    "low_balance_note": "\n\n⚠️ Low balance. Add funds first.",
    "low_balance_title": "Low balance", "low_balance_body": "Not enough balance for this order. Please add funds.",
    "order_fail_title": "Order failed", "order_fail_body": "The order could not be placed. You were refunded.",
    "order_saved_title": "Order received", "order_saved_body": "Your order was sent. The record may take a moment to appear.",
    "order_forbidden_title": "Not allowed", "order_forbidden_body": "This order is not yours.",
    "fav_on": "⭐ Added to favorites.", "fav_off": "Removed from favorites.",
    "favs_head": "⭐ Your favorite services:", "favs_empty": "⭐ No favorites yet.",
    "search_ask": "🔎 Type a service name.", "search_none": "⚠️ Nothing found. Try another name.",
    "orders_title": "My orders", "orders_empty": "No orders yet.",
    "report_title": "Order {no}",
    "report_body": "🛍 Service: <b>{svc}</b>\n📊 Quantity: {qty}\n💵 Cost: {cost}\n🕒 Time: {time}\n🔄 Refill: {refill}",
    "refill_done": "Refill requested (#{rid})", "refill_active": "Refill available ({days} days)", "refill_none": "No refill",
    "refill_timer": "⏳ Refill ends: {date}",
    "refill_unavailable_title": "No refill", "refill_unavailable_body": "Refill is not available for this order now.",
    "refill_ok_title": "Refill sent", "refill_ok_body": "Order <code>{no}</code> · refill ID <code>{rid}</code>",
    "refill_fail_title": "Refill failed", "refill_fail_body": "Please try again shortly.",
    "live_body": "📡 Order <code>{no}</code>\nStatus: <b>{st}</b>\n{bar}\nStart count: {start}\nRemaining: {left}",
    "live_fail": "⚠️ Couldn't fetch the status right now. Try again shortly.",
    "done_completed": "✅ Your order <code>{no}</code> ({name}) is completed.",
    "done_partial": "⚠️ Your order <code>{no}</code> ({name}) was partially completed.",
    "done_canceled": "❌ Your order <code>{no}</code> ({name}) was canceled. Contact support.",
    "contact_support": "Contact support: @{sup}", "contact_none": "Support username is not set yet.",
    "redeem_title": "Redeem code", "redeem_prompt": "Send your redeem code.",
    "redeem_ok_title": "Congratulations!", "redeem_ok_body": "{amt} was added to your wallet.",
    "redeem_used_title": "Already used", "redeem_used_body": "You have already used this code.",
    "redeem_expired_title": "Code finished", "redeem_expired_body": "This code has reached its usage limit.",
    "redeem_bad_title": "Invalid code", "redeem_bad_body": "The code is wrong or disabled.",
    "rel_title": "New update", "rel_none": "No updates yet.", "rel_version": "Version", "rel_no_note": "No details were provided.",
    "ch_new_order": "🛒 <b>New order</b>", "ch_order_no": "🧾 Order", "ch_buyer": "👤 Buyer", "ch_category": "📂 Category",
    "ch_service": "🛍 Service", "ch_link": "🔗 Link", "ch_link_hidden": "🔒 Hidden", "ch_qty": "📊 Quantity",
    "ch_cost": "💵 Cost", "ch_time": "🕒 Time",
    "st_active": "✅ Active", "st_banned_perm": "🚫 Permanently banned", "st_banned_temp": "⏳ Temporarily banned",
}

TEXT = {"bn": BN, "en": EN}


def tr(lang, key, **kw):
    table = TEXT.get(lang) or BN
    text = table.get(key)
    if text is None:
        text = BN.get(key, key)
    if kw:
        try:
            return text.format(**kw)
        except (KeyError, IndexError, ValueError):
            return text
    return text


def both(key, sep="\n"):
    return tr("bn", key) + sep + tr("en", key)


def fancy(text):
    """ইংরেজি অক্ষর বোল্ড ইউনিকোডে (শিরোনামের জন্য)।"""
    out = []
    for ch in str(text):
        if "A" <= ch <= "Z":
            out.append(chr(0x1D5D4 + ord(ch) - 65))
        elif "a" <= ch <= "z":
            out.append(chr(0x1D5EE + ord(ch) - 97))
        elif "0" <= ch <= "9":
            out.append(chr(0x1D7EC + ord(ch) - 48))
        else:
            out.append(ch)
    return "".join(out)
