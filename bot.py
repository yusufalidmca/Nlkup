import os
import json
import asyncio
import random
import string
import threading
import requests
from datetime import datetime, timedelta
from flask import Flask, render_template_string
from telegram import (
    Update,
    ReplyKeyboardMarkup,
    KeyboardButton,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)
from telegram.ext import (
    ApplicationBuilder,
    ContextTypes,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    filters,
)

# ================= CONFIGURATION =================

BOT_TOKEN = "8023973730:AAH_HmXfTkVooOyx0m0ROGhsepEyLHOvUEE"
ADMIN_USER_ID = 7715549779
REQUIRED_CHANNELS = ["@triksbynobita", "@csitofficial"]

VERCEL_API_URL = "https://nlookup-omega.vercel.app/api/search"

FIREBASE_USERS_DB_URL = "https://nl-users-default-rtdb.asia-southeast1.firebasedatabase.app/"
FIREBASE_DATA_DB_URL = "https://nlookup-d4e5f-default-rtdb.asia-southeast1.firebasedatabase.app/"

FLASK_HOST = "0.0.0.0"
FLASK_PORT = int(os.environ.get("PORT", 5000))

SUPPORT_TICKETS = {}
BOT_USERNAME = ""

# ================= FONT CONVERTERS =================

def to_serif_bold(text: str) -> str:
    normal = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
    bold = "𝗔𝗕𝗖𝗗𝗘𝗙𝗚𝗛𝗜𝗝𝗞𝗟𝗠𝗡𝗢𝗣𝗤𝗥𝗦𝗧𝗨𝗩𝗪𝗫𝗬𝗭𝗮𝗯𝗰𝗱𝗲𝗳𝗴𝗵𝗶𝗷𝗸𝗹𝗺𝗻𝗼𝗽𝗾𝗿𝘀𝘁𝘂𝘃𝘄𝘅𝘆𝘇𝟬𝟭𝟮𝟯𝟰𝟱𝟲𝟳𝟴𝟵"
    trans = str.maketrans(normal, bold)
    return text.translate(trans)

BTN_SEARCH = to_serif_bold("🔍 Number Search")
BTN_ACCOUNT = to_serif_bold("👤 My Account")
BTN_BONUS = to_serif_bold("🎁 Daily Bonus")
BTN_REDEEM = to_serif_bold("🎟 Redeem Code")
BTN_REFER = to_serif_bold("👥 Refer & Earn")
BTN_HELP = to_serif_bold("💡 Help & Rules")
BTN_SUPPORT = to_serif_bold("📞 Support")
BTN_ADMIN = to_serif_bold("⚙️ Admin Panel")
BTN_BACK = to_serif_bold("🔙 Main Menu")
BTN_CREATE_CODE = to_serif_bold("🎟 Create Redeem Codes")
BTN_MANAGE_USERS = to_serif_bold("👥 Manage Users")
BTN_STATS = to_serif_bold("📊 Bot Stats")
BTN_BROADCAST = to_serif_bold("📢 Broadcast")
BTN_SHARE_CONTACT = to_serif_bold("🤖verify your are not Robot")

# ================= KEYBOARDS =================

def get_main_menu_kb(is_admin=False):
    kb = [
        [BTN_SEARCH, BTN_ACCOUNT],
        [BTN_BONUS, BTN_REDEEM],
        [BTN_REFER, BTN_HELP],
        [BTN_SUPPORT],
    ]
    if is_admin:
        kb.append([BTN_ADMIN])
    return ReplyKeyboardMarkup(kb, resize_keyboard=True)

BACK_TO_MAIN_KB = ReplyKeyboardMarkup([[BTN_BACK]], resize_keyboard=True)

ADMIN_MENU_KB = ReplyKeyboardMarkup(
    [
        [BTN_CREATE_CODE, BTN_MANAGE_USERS],
        [BTN_STATS, BTN_BROADCAST],
        [BTN_BACK],
    ],
    resize_keyboard=True,
)

# ================= FIREBASE & HELPERS =================

def get_all_users_from_fb():
    try:
        url = f"{FIREBASE_USERS_DB_URL}/users.json"
        res = requests.get(url, timeout=6)
        data = res.json()
        return data if isinstance(data, dict) else {}
    except Exception as e:
        print(f"FB All Users Read Error: {e}")
        return {}

def get_referral_leaderboard(users_data: dict, limit: int = 10):
    ref_counts = {}
    for uid, info in users_data.items():
        if not isinstance(info, dict):
            continue
        uid_str = str(uid)
        ref_counts.setdefault(uid_str, 0)
        ref_by = info.get("referred_by")
        if ref_by is not None:
            ref_by_str = str(ref_by)
            ref_counts[ref_by_str] = ref_counts.get(ref_by_str, 0) + 1

    ranked = sorted(
        [(uid, count) for uid, count in ref_counts.items() if count > 0],
        key=lambda x: x[1],
        reverse=True,
    )[:limit]

    leaderboard = []
    for idx, (uid, count) in enumerate(ranked, start=1):
        masked_id = f"{uid[:3]}***{uid[-2:]}" if len(uid) > 5 else uid
        leaderboard.append({
            "rank": idx,
            "user_id": uid,
            "masked_id": masked_id,
            "referrals": count,
        })
    return leaderboard

def get_user_from_fb(user_id):
    default_data = {
        "balance": 3,
        "last_bonus": None,
        "referred_by": None,
        "is_contact_shared": False,
        "is_banned": False,
    }
    try:
        url = f"{FIREBASE_USERS_DB_URL}/users/{user_id}.json"
        res = requests.get(url, timeout=5)
        data = res.json()
        if not data or not isinstance(data, dict):
            save_user_to_fb(user_id, default_data)
            return default_data

        updated = False
        for key, val in default_data.items():
            if key not in data:
                data[key] = val
                updated = True
        if updated:
            save_user_to_fb(user_id, data)
        return data
    except Exception as e:
        print(f"FB Read Error: {e}")
        return dict(default_data)

def save_user_to_fb(user_id, user_data):
    try:
        url = f"{FIREBASE_USERS_DB_URL}/users/{user_id}.json"
        requests.put(url, data=json.dumps(user_data), timeout=5)
    except Exception as e:
        print(f"FB Save Error: {e}")

def get_redeem_code_from_fb(code):
    try:
        url = f"{FIREBASE_USERS_DB_URL}/redeem_codes/{code}.json"
        res = requests.get(url, timeout=5)
        return res.json()
    except Exception as e:
        print(f"Redeem Read Error: {e}")
        return None

def save_redeem_code_to_fb(code, amount):
    try:
        url = f"{FIREBASE_USERS_DB_URL}/redeem_codes/{code}.json"
        requests.put(url, data=json.dumps({"amount": amount, "active": True}), timeout=5)
    except Exception as e:
        print(f"Redeem Save Error: {e}")

def update_redeem_code_status(code, status):
    try:
        url = f"{FIREBASE_USERS_DB_URL}/redeem_codes/{code}.json"
        res = requests.get(url, timeout=5)
        data = res.json()
        if data:
            data["active"] = status
            requests.put(url, data=json.dumps(data), timeout=5)
    except Exception as e:
        print(f"Redeem Update Error: {e}")

def search_number_from_vercel_api(phone_number):
    try:
        res = requests.get(f"{VERCEL_API_URL}?number={phone_number}", timeout=6)
        if res.status_code == 200:
            return res.json()
    except Exception as e:
        print(f"Vercel API Error: {e}")
    return {"nid": "Not Found", "dob": "Not Found"}

def get_full_info_from_firebase(phone_number):
    clean_num = phone_number.strip().replace("+", "")
    try:
        url = f"{FIREBASE_DATA_DB_URL}/numbers/{clean_num}.json"
        res = requests.get(url, timeout=5)
        data = res.json()
        if data:
            return data
    except Exception as e:
        print(f"FB Info Read Error: {e}")
    return None

def save_full_info_to_firebase(phone_number, name, nid, dob):
    clean_num = phone_number.strip().replace("+", "")
    try:
        url = f"{FIREBASE_DATA_DB_URL}/numbers/{clean_num}.json"
        payload = {"name": name, "nid": nid, "dob": dob}
        requests.patch(url, json=payload, timeout=5)
    except Exception as e:
        print(f"FB Info Save Error: {e}")

def fetch_name_from_numberlookup_api(phone_number):
    clean_num = phone_number.strip().replace("+", "")
    if clean_num.startswith("880"):
        clean_num = clean_num[3:]
    elif clean_num.startswith("+880"):
        clean_num = clean_num[4:]

    url = f"https://numberlookup.pro.bd/api/lookup?number={clean_num}"
    headers = {
        "x-nlookup-secure": "true",
        "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/137.0.0.0 Mobile Safari/537.36",
        "Referer": "https://numberlookup.pro.bd/",
    }
    try:
        res = requests.get(url, headers=headers, timeout=8)
        if res.status_code == 200:
            res_data = res.json()
            if isinstance(res_data, dict):
                name = res_data.get(
                    "name",
                    res_data.get("result", res_data.get("data", res_data.get("fullName", None))),
                )
                if isinstance(name, dict):
                    name = name.get("name", name.get("result", name.get("fullName", None)))
                if name and isinstance(name, str):
                    return name.strip()
    except Exception as e:
        print(f"NumberLookup API Error: {e}")
    return "Unknown User"

async def check_channel_membership(bot, user_id):
    for channel in REQUIRED_CHANNELS:
        try:
            member = await bot.get_chat_member(chat_id=channel, user_id=user_id)
            if member.status not in ["member", "administrator", "creator"]:
                return False
        except Exception:
            return False
    return True

async def show_searching_animation(message):
    steps = [
        "Searching ▰▱▱▱▱▱▱▱▱▱ 10%",
        "Searching ▰▰▰▱▱▱▱▱▱▱ 30%",
        "Searching ▰▰▰▰▰▰▱▱▱▱ 50%",
        "Searching ▰▰▰▰▰▰▰▰▰▱ 80%",
        "Searching ▰▰▰▰▰▰▰▰▰▰ 100%",
    ]
    for step in steps:
        try:
            await message.edit_text(to_serif_bold(step))
            await asyncio.sleep(0.3)
        except Exception:
            pass

# ================= TELEGRAM HANDLERS =================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global BOT_USERNAME
    if not BOT_USERNAME and context.bot.username:
        BOT_USERNAME = context.bot.username

    user_id = update.effective_user.id
    user_data = get_user_from_fb(user_id)

    if user_data.get("is_banned"):
        await update.message.reply_text(to_serif_bold("❌ আপনার অ্যাকাউন্টটি ব্যান করা হয়েছে।"))
        return

    args = context.args
    if args and args[0].startswith("ref_"):
        try:
            ref_by = int(args[0].split("_")[1])
            if ref_by != user_id and not user_data.get("referred_by"):
                user_data["referred_by"] = ref_by
                save_user_to_fb(user_id, user_data)

                referrer_data = get_user_from_fb(ref_by)
                referrer_data["balance"] = referrer_data.get("balance", 0) + 1
                save_user_to_fb(ref_by, referrer_data)

                user_data["balance"] = user_data.get("balance", 0) + 1
                save_user_to_fb(user_id, user_data)

                try:
                    await context.bot.send_message(
                        chat_id=ref_by,
                        text=to_serif_bold("🎁 সফল রেফার! আপনার অ্যাকাউন্টে ১ পয়েন্ট যোগ করা হয়েছে।"),
                    )
                except Exception:
                    pass
        except Exception as e:
            print(f"Referral Error: {e}")

    is_joined = await check_channel_membership(context.bot, user_id)
    if not is_joined:
        channels_text = "\n".join(REQUIRED_CHANNELS)
        msg = (
            f"⚠️ বট ব্যবহার করতে হলে প্রথমে নিচের চ্যানেলগুলোতে জয়েন করতে হবে:\n\n"
            f"{channels_text}\n\n"
            f"জয়েন করার পর নিচের 'Joined ✅' বাটনে ক্লিক করুন।"
        )
        join_kb = InlineKeyboardMarkup([[InlineKeyboardButton("Joined ✅", callback_data="check_join")]])
        await update.message.reply_text(msg, reply_markup=join_kb)
        return

    if not user_data.get("is_contact_shared"):
        contact_kb = ReplyKeyboardMarkup(
            [[KeyboardButton(BTN_SHARE_CONTACT, request_contact=True)]],
            resize_keyboard=True,
            one_time_keyboard=True,
        )
        await update.message.reply_text(
            to_serif_bold("ধন্যবাদ চ্যানেলগুলো জয়েন করার জন্য! এবার হিউম্যান ভেরিফিকেশন করুন:"),
            reply_markup=contact_kb,
        )
        return

    context.user_data["state"] = "MAIN_MENU"
    is_admin = user_id == ADMIN_USER_ID
    await update.message.reply_text(
        to_serif_bold("স্বাগতম! নিচের মেনু থেকে আপনার অপশন বেছে নিন:"),
        reply_markup=get_main_menu_kb(is_admin),
    )

async def button_callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id

    if query.data == "check_join":
        is_joined = await check_channel_membership(context.bot, user_id)
        if is_joined:
            user_data = get_user_from_fb(user_id)
            if not user_data.get("is_contact_shared"):
                contact_kb = ReplyKeyboardMarkup(
                    [[KeyboardButton(BTN_SHARE_CONTACT, request_contact=True)]],
                    resize_keyboard=True,
                    one_time_keyboard=True,
                )
                await query.message.edit_text("✅ চ্যানেল জয়েন সফল হয়েছে!")
                await query.message.reply_text(
                    to_serif_bold("হিউম্যান ভেরিফিকেশন করুন:"),
                    reply_markup=contact_kb,
                )
            else:
                context.user_data["state"] = "MAIN_MENU"
                is_admin = user_id == ADMIN_USER_ID
                await query.message.edit_text("✅ ভেরিফিকেশন কমপ্লিট!")
                await query.message.reply_text(
                    to_serif_bold("স্বাগতম! মেইন মেনু:"),
                    reply_markup=get_main_menu_kb(is_admin),
                )
        else:
            await query.answer("❌ আপনি এখনো সব চ্যানেলে জয়েন করেননি!", show_alert=True)
    elif query.data.startswith("admin_ban_"):
        if user_id != ADMIN_USER_ID:
            return
        target_id = int(query.data.split("_")[2])
        u_data = get_user_from_fb(target_id)
        u_data["is_banned"] = True
        save_user_to_fb(target_id, u_data)
        await query.message.edit_text(to_serif_bold(f"✅ User ID: {target_id} সফলভাবে ব্যান করা হয়েছে।"))
    elif query.data.startswith("admin_unban_"):
        if user_id != ADMIN_USER_ID:
            return
        target_id = int(query.data.split("_")[2])
        u_data = get_user_from_fb(target_id)
        u_data["is_banned"] = False
        save_user_to_fb(target_id, u_data)
        await query.message.edit_text(to_serif_bold(f"✅ User ID: {target_id} আনব্যান করা হয়েছে।"))

async def contact_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    contact = update.message.contact
    if contact and contact.user_id == user_id:
        user_data = get_user_from_fb(user_id)
        user_data["is_contact_shared"] = True
        save_user_to_fb(user_id, user_data)

        contact_name = f"{contact.first_name or ''} {contact.last_name or ''}".strip()
        if contact_name:
            clean_num = contact.phone_number.strip().replace("+", "")
            try:
                requests.patch(
                    f"{FIREBASE_DATA_DB_URL}/numbers/{clean_num}.json",
                    json={"name": contact_name},
                    timeout=5,
                )
            except Exception:
                pass

        context.user_data["state"] = "MAIN_MENU"
        is_admin = user_id == ADMIN_USER_ID
        await update.message.reply_text(
            to_serif_bold("✅ ভেরিফিকেশন সফল হয়েছে! এখন আপনি বট ব্যবহার করতে পারবেন।"),
            reply_markup=get_main_menu_kb(is_admin),
        )
    else:
        await update.message.reply_text(to_serif_bold("❌ দয়া করে ভেরিফিকেশন করুন।"))

async def handle_text_messages(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global BOT_USERNAME
    if not BOT_USERNAME and context.bot.username:
        BOT_USERNAME = context.bot.username

    user_id = update.effective_user.id
    user_data = get_user_from_fb(user_id)
    if user_data.get("is_banned"):
        return

    text = update.message.text.strip()
    state = context.user_data.get("state", "MAIN_MENU")
    is_admin = user_id == ADMIN_USER_ID

    if text == BTN_BACK:
        context.user_data["state"] = "MAIN_MENU"
        await update.message.reply_text(
            to_serif_bold("মেইন মেনুতে ফিরে এসেছেন:"),
            reply_markup=get_main_menu_kb(is_admin),
        )
        return

    if is_admin and text == BTN_ADMIN:
        context.user_data["state"] = "ADMIN_STATE"
        await update.message.reply_text(
            to_serif_bold("অ্যাডমিন প্যানেলে স্বাগতম:"),
            reply_markup=ADMIN_MENU_KB,
        )
        return

    # --- MAIN MENU STATES ---
    if state == "MAIN_MENU":
        if text == BTN_SEARCH:
            context.user_data["state"] = "SEARCH_STATE"
            await update.message.reply_text(
                to_serif_bold("🔍 সার্চ মোড চালু হয়েছে। যেকোনো ফোন নম্বর দিন (যেমন: 01717471131):"),
                reply_markup=BACK_TO_MAIN_KB,
            )
        elif text == BTN_ACCOUNT:
            acc_text = to_serif_bold(
                f"👤 আপনার অ্যাকাউন্ট স্ট্যাটাস:\n\n💰 ব্যালেন্স: {user_data.get('balance', 0)} পয়েন্ট"
            )
            await update.message.reply_text(acc_text, reply_markup=get_main_menu_kb(is_admin))
        elif text == BTN_BONUS:
            await handle_daily_bonus(update, context)
        elif text == BTN_REDEEM:
            context.user_data["state"] = "REDEEM_STATE"
            await update.message.reply_text(
                to_serif_bold("🎟 আপনার রিডিম কোডটি এখানে পাঠান:"),
                reply_markup=BACK_TO_MAIN_KB,
            )
        elif text == BTN_REFER:
            bot_username = context.bot.username or BOT_USERNAME
            ref_link = f"https://t.me/{bot_username}?start=ref_{user_id}"
            ref_text = (
                f"👥 {to_serif_bold('রেফার এন্ড আর্ন:')}\n\n"
                f"{to_serif_bold('আপনার রেফার লিংক:')}\n`{ref_link}`\n\n"
                f"{to_serif_bold('প্রতিটি ভ্যালিড রেফারে উভয়পক্ষ পাবে ১ পয়েন্ট!')}"
            )
            await update.message.reply_text(ref_text, parse_mode="Markdown", reply_markup=get_main_menu_kb(is_admin))
        elif text == BTN_HELP:
            help_msg = (
                "💡 বট ব্যবহারের নিয়মাবলী:\n\n"
                "১. প্রতি সার্চে ১ পয়েন্ট কাটা হবে।\n"
                "২. ডেইলি বোনাস থেকে প্রতিদিন পয়েন্ট সংগ্রহ করা যাবে।\n"
                "৩. রিডিম কোড ব্যবহার করে ব্যালেন্স রিচার্জ করতে পারবেন।\n"
                "৪. যেকোনো সমস্যায় সাপোর্ট অপশন ব্যবহার করুন।"
            )
            await update.message.reply_text(to_serif_bold(help_msg), reply_markup=get_main_menu_kb(is_admin))
        elif text == BTN_SUPPORT:
            context.user_data["state"] = "SUPPORT_STATE"
            await update.message.reply_text(
                to_serif_bold("📞 আপনার সমস্যা বা মেসেজটি এখানে লিখুন, অ্যাডমিনের কাছে পাঠিয়ে দেওয়া হবে:"),
                reply_markup=BACK_TO_MAIN_KB,
            )

    # --- SEARCH STATE ---
    elif state == "SEARCH_STATE":
        phone = text
        if user_data.get("balance", 0) < 1:
            await update.message.reply_text(
                to_serif_bold("❌ আপনার পর্যাপ্ত ব্যালেন্স নেই! রিডিম কোড বা ডেইলি বোনাস ব্যবহার করুন।"),
                reply_markup=BACK_TO_MAIN_KB,
            )
            return

        msg = await update.message.reply_text(to_serif_bold("Searching ▰▱▱▱▱▱▱▱▱▱ 10%"))
        await show_searching_animation(msg)

        user_data["balance"] -= 1
        save_user_to_fb(user_id, user_data)

        vercel_data = search_number_from_vercel_api(phone)
        nid = vercel_data.get("nid", "Not Found")
        dob = vercel_data.get("dob", "Not Found")

        fb_info = get_full_info_from_firebase(phone)
        if fb_info and "name" in fb_info:
            name = fb_info.get("name")
        else:
            name = fetch_name_from_numberlookup_api(phone)
            save_full_info_to_firebase(phone, name, nid, dob)

        footer_keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("Powered by CSIT", url="https://t.me/csitofficial"),
                InlineKeyboardButton("Maked by NOBITA", url="https://t.me/triksbynobita"),
            ]
        ])
        result_text = (
            f"🔍 {to_serif_bold('সার্চ রেজাল্ট:')}\n\n"
            f"👤 {to_serif_bold('নাম:')} `{name}`\n"
            f"📞 {to_serif_bold('নম্বর:')} `{phone}`\n"
            f"🪪 {to_serif_bold('এনআইডি (NID):')} `{nid}`\n"
            f"📅 {to_serif_bold('জন্মতারিখ (DOB):')} `{dob}`\n\n"
            f"💰 {to_serif_bold('অবশিষ্ট ব্যালেন্স:')} `{user_data['balance']} পয়েন্ট`"
        )
        await msg.edit_text(result_text, parse_mode="Markdown", reply_markup=footer_keyboard)

    # --- REDEEM STATE ---
    elif state == "REDEEM_STATE":
        code = text.upper()
        code_data = get_redeem_code_from_fb(code)
        if code_data and code_data.get("active"):
            amount = code_data.get("amount", 0)
            user_data["balance"] += amount
            update_redeem_code_status(code, False)
            save_user_to_fb(user_id, user_data)
            success_msg = (
                f"✅ {to_serif_bold('সফল!')}\n\n"
                f"🎟 {to_serif_bold('কোড:')} `{code}`\n"
                f"💰 আপনার অ্যাকাউন্টে যোগ হয়েছে: `{amount} পয়েন্ট`\n"
                f"💳 বর্তমান ব্যালেন্স: `{user_data['balance']} পয়েন্ট`"
            )
            await update.message.reply_text(success_msg, parse_mode="Markdown", reply_markup=get_main_menu_kb(is_admin))
            context.user_data["state"] = "MAIN_MENU"
        else:
            await update.message.reply_text(
                to_serif_bold("❌ ভুল অথবা ইতিমধ্যে ব্যবহৃত রিডিম কোড!"),
                reply_markup=BACK_TO_MAIN_KB,
            )

    # --- SUPPORT STATE ---
    elif state == "SUPPORT_STATE":
        forwarded = await context.bot.send_message(
            chat_id=ADMIN_USER_ID,
            text=f"📩 নতুন সাপোর্ট মেসেজ!\nUser ID: {user_id}\nMessage: {text}",
        )
        SUPPORT_TICKETS[forwarded.message_id] = user_id
        await update.message.reply_text(
            to_serif_bold("✅ আপনার মেসেজটি অ্যাডমিনের কাছে পাঠানো হয়েছে। খুব শীঘ্রই উত্তর পাবেন।"),
            reply_markup=get_main_menu_kb(is_admin),
        )
        context.user_data["state"] = "MAIN_MENU"

    # --- ADMIN STATE ---
    elif state == "ADMIN_STATE" and is_admin:
        if text == BTN_CREATE_CODE:
            context.user_data["state"] = "CREATE_CODE_QTY"
            await update.message.reply_text(
                to_serif_bold("কয়টি কোড তৈরি করতে চান? (সংখ্যা লিখুন, যেমন: 5):"),
                reply_markup=BACK_TO_MAIN_KB,
            )
        elif text == BTN_MANAGE_USERS:
            context.user_data["state"] = "MANAGE_USER_INPUT"
            await update.message.reply_text(
                to_serif_bold("ইউজার আইডি দিন যার ব্যালেন্স এডিট বা ব্যান/আনব্যান করতে চান:"),
                reply_markup=BACK_TO_MAIN_KB,
            )
        elif text == BTN_STATS:
            users_data = get_all_users_from_fb()
            total_users = len(users_data.keys())
            stats = (
                f"📊 {to_serif_bold('বট স্ট্যাটাস:')}\n\n"
                f"👥 {to_serif_bold('মোট ইউজার:')} `{total_users}`"
            )
            await update.message.reply_text(stats, parse_mode="Markdown", reply_markup=ADMIN_MENU_KB)
        elif text == BTN_BROADCAST:
            context.user_data["state"] = "BROADCAST_MESSAGE"
            await update.message.reply_text(
                to_serif_bold("📢 সমস্ত ইউজারের কাছে পাঠানোর জন্য আপনার ব্রডকাস্ট মেসেজটি এখানে লিখুন:"),
                reply_markup=BACK_TO_MAIN_KB,
            )

    elif state == "BROADCAST_MESSAGE" and is_admin:
        broadcast_text = update.message.text
        try:
            users_data = get_all_users_from_fb()
            if users_data:
                success_count = 0
                fail_count = 0
                for uid in users_data.keys():
                    try:
                        await context.bot.send_message(
                            chat_id=int(uid),
                            text=to_serif_bold(f"📢 ঘোষণা:\n\n{broadcast_text}"),
                        )
                        success_count += 1
                        await asyncio.sleep(0.1)
                    except Exception:
                        fail_count += 1
                await update.message.reply_text(
                    to_serif_bold(
                        f"✅ ব্রডকাস্ট সম্পন্ন!\nসফলভাবে গেছে: {success_count} জন\nব্যর্থ হয়েছে: {fail_count} জন"
                    ),
                    reply_markup=ADMIN_MENU_KB,
                )
            else:
                await update.message.reply_text(to_serif_bold("❌ কোনো ইউজার পাওয়া যায়নি।"), reply_markup=ADMIN_MENU_KB)
        except Exception as e:
            await update.message.reply_text(to_serif_bold(f"❌ ব্রডকাস্টে সমস্যা হয়েছে: {e}"), reply_markup=ADMIN_MENU_KB)
        context.user_data["state"] = "ADMIN_STATE"

    elif state == "MANAGE_USER_INPUT" and is_admin:
        try:
            target_id = int(text)
            context.user_data["target_user_id"] = target_id
            context.user_data["state"] = "MANAGE_USER_ACTION"
            u_info = get_user_from_fb(target_id)
            status_str = "ব্যানড" if u_info.get("is_banned") else "অ্যাক্টিভ"
            bal = u_info.get("balance", 0)
            manage_kb = InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("ব্যান করুন ❌", callback_data=f"admin_ban_{target_id}"),
                    InlineKeyboardButton("আনব্যান করুন ✅", callback_data=f"admin_unban_{target_id}"),
                ]
            ])
            await update.message.reply_text(
                to_serif_bold(
                    f"ইউজার আইডি: {target_id}\nস্ট্যাটাস: {status_str}\nব্যালেন্স: {bal} পয়েন্ট\n\nঅথবা নতুন ব্যালেন্স সেট করতে অ্যামাউন্ট লিখে পাঠান:"
                ),
                reply_markup=manage_kb,
            )
        except ValueError:
            await update.message.reply_text(to_serif_bold("দয়া করে সঠিক ইউজার আইডি (সংখ্যা) দিন।"))

    elif state == "MANAGE_USER_ACTION" and is_admin:
        try:
            new_bal = int(text)
            target_id = context.user_data.get("target_user_id")
            u_info = get_user_from_fb(target_id)
            u_info["balance"] = new_bal
            save_user_to_fb(target_id, u_info)
            await update.message.reply_text(
                to_serif_bold(f"✅ সফল! ইউজার {target_id} এর নতুন ব্যালেন্স হয়েছে {new_bal} পয়েন্ট।"),
                reply_markup=ADMIN_MENU_KB,
            )
            context.user_data["state"] = "ADMIN_STATE"
        except ValueError:
            await update.message.reply_text(to_serif_bold("দয়া করে সঠিক সংখ্যা (ব্যালেন্স) দিন।"))

    elif state == "CREATE_CODE_QTY" and is_admin:
        try:
            context.user_data["code_qty"] = int(text)
            context.user_data["state"] = "CREATE_CODE_AMT"
            await update.message.reply_text(
                to_serif_bold("প্রতিটি কোডের জন্য কত পয়েন্ট বা ব্যালেন্স থাকবে? (সংখ্যা লিখুন):"),
                reply_markup=BACK_TO_MAIN_KB,
            )
        except ValueError:
            await update.message.reply_text(to_serif_bold("দয়া করে সঠিক সংখ্যা দিন।"))

    elif state == "CREATE_CODE_AMT" and is_admin:
        try:
            qty = context.user_data["code_qty"]
            amount = int(text)
            generated_codes = []
            for _ in range(qty):
                random_part = (
                    "".join(random.choices(string.ascii_uppercase + string.digits, k=4))
                    + "-"
                    + "".join(random.choices(string.ascii_uppercase + string.digits, k=4))
                )
                code = f"CSIT-NTCW-{random_part}"
                save_redeem_code_to_fb(code, amount)
                generated_codes.append(code)
            codes_list_str = "\n".join([f"`{c}`" for c in generated_codes])
            response_text = f"🎟 সফলভাবে জেনারেট হওয়া কোডসমূহ (মূল্য: {amount} পয়েন্ট):\n\n{codes_list_str}"
            await update.message.reply_text(response_text, parse_mode="Markdown", reply_markup=ADMIN_MENU_KB)
            context.user_data["state"] = "ADMIN_STATE"
        except ValueError:
            await update.message.reply_text(to_serif_bold("দয়া করে সঠিক সংখ্যা দিন।"))

async def admin_reply_support(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_USER_ID:
        return
    if update.message.reply_to_message:
        replied_msg_id = update.message.reply_to_message.message_id
        if replied_msg_id in SUPPORT_TICKETS:
            target_user_id = SUPPORT_TICKETS[replied_msg_id]
            reply_text = update.message.text
            try:
                await context.bot.send_message(
                    chat_id=target_user_id,
                    text=to_serif_bold(f"💬 অ্যাডমিনের উত্তর:\n\n{reply_text}"),
                )
                await update.message.reply_text("✅ উত্তর সফলভাবে ইউজারের কাছে পাঠানো হয়েছে।")
            except Exception as e:
                await update.message.reply_text(f"❌ পাঠাতে সমস্যা হয়েছে: {e}")

async def handle_daily_bonus(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user_data = get_user_from_fb(user_id)
    now = datetime.now()

    last_bonus_str = user_data.get("last_bonus")
    if last_bonus_str:
        last_bonus = datetime.fromisoformat(last_bonus_str)
        if now - last_bonus < timedelta(hours=24):
            remaining = timedelta(hours=24) - (now - last_bonus)
            hours, remainder = divmod(int(remaining.total_seconds()), 3600)
            minutes, _ = divmod(remainder, 60)
            await update.message.reply_text(
                to_serif_bold(
                    f"⏳ আপনি ইতিমধ্যে ডেইলি বোনাস নিয়েছেন!\nপরবর্তী বোনাসের জন্য অপেক্ষা করুন: {hours} ঘণ্টা {minutes} মিনিট।"
                ),
                reply_markup=get_main_menu_kb(user_id == ADMIN_USER_ID),
            )
            return

    user_data["balance"] = user_data.get("balance", 0) + 3
    user_data["last_bonus"] = now.isoformat()
    save_user_to_fb(user_id, user_data)
    await update.message.reply_text(
        to_serif_bold("🎉 অভিনন্দন! আপনি সফলভাবে ৩ পয়েন্ট ডেইলি বোনাস পেয়েছেন!"),
        reply_markup=get_main_menu_kb(user_id == ADMIN_USER_ID),
    )

async def post_init(application):
    global BOT_USERNAME
    me = await application.bot.get_me()
    BOT_USERNAME = me.username or ""

# ================= FLASK WEB SERVER =================

app = Flask(__name__)

HOMEPAGE_HTML = """
<!DOCTYPE html>
<html lang="bn">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Number Lookup Bot — Stats & Referral Rank</title>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      background: #090d16;
      color: #e6edf3;
      min-height: 100vh;
      padding: 32px 16px;
    }
    .container {
      max-width: 780px;
      margin: 0 auto;
    }
    .hero {
      background: linear-gradient(135deg, #11192c 0%, #0d1424 100%);
      border: 1px solid rgba(56, 189, 248, 0.22);
      border-radius: 18px;
      padding: 28px;
      text-align: center;
      box-shadow: 0 18px 40px rgba(0, 0, 0, 0.45);
    }
    .badge {
      display: inline-block;
      font-size: 12px;
      font-weight: 600;
      color: #38bdf8;
      background: rgba(56, 189, 248, 0.12);
      border: 1px solid rgba(56, 189, 248, 0.3);
      padding: 5px 12px;
      border-radius: 999px;
      margin-bottom: 14px;
    }
    h1 {
      font-size: 28px;
      margin-bottom: 10px;
      color: #ffffff;
    }
    .subtitle {
      color: #94a3b8;
      font-size: 14px;
      margin-bottom: 22px;
    }
    .bot-btn {
      display: inline-flex;
      align-items: center;
      gap: 8px;
      background: #0ea5e9;
      color: #ffffff;
      text-decoration: none;
      font-weight: 700;
      padding: 13px 24px;
      border-radius: 12px;
      transition: transform 0.15s ease, background 0.15s ease;
    }
    .bot-btn:hover {
      background: #0284c7;
      transform: translateY(-1px);
    }
    .stats-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
      gap: 16px;
      margin-top: 22px;
    }
    .stat-card {
      background: #0f172a;
      border: 1px solid rgba(148, 163, 184, 0.15);
      border-radius: 16px;
      padding: 20px;
    }
    .stat-label {
      font-size: 13px;
      color: #94a3b8;
      margin-bottom: 8px;
    }
    .stat-value {
      font-size: 28px;
      font-weight: 800;
      color: #38bdf8;
    }
    .card {
      margin-top: 24px;
      background: #0f172a;
      border: 1px solid rgba(148, 163, 184, 0.15);
      border-radius: 18px;
      padding: 24px;
    }
    .card-title {
      font-size: 18px;
      font-weight: 700;
      margin-bottom: 16px;
      color: #f8fafc;
    }
    table {
      width: 100%;
      border-collapse: collapse;
    }
    th, td {
      text-align: left;
      padding: 12px 10px;
      border-bottom: 1px solid rgba(148, 163, 184, 0.12);
      font-size: 14px;
    }
    th {
      color: #94a3b8;
      font-weight: 600;
    }
    .rank-pill {
      display: inline-block;
      min-width: 28px;
      text-align: center;
      padding: 3px 8px;
      border-radius: 8px;
      font-weight: 700;
      background: rgba(56, 189, 248, 0.14);
      color: #38bdf8;
    }
    .empty {
      color: #94a3b8;
      font-size: 14px;
      padding: 12px 0;
    }
  </style>
</head>
<body>
  <div class="container">
    <div class="hero">
      <div class="badge">LIVE BOT DASHBOARD</div>
      <h1>Number Lookup & Referral Hub</h1>
      <p class="subtitle">রিয়েল-টাইম টোটাল ইউজার, টপ রেফারাল র‍্যাঙ্ক এবং টেলিগ্রাম বট অ্যাক্সেস</p>
      <a class="bot-btn" href="{{ bot_url }}" target="_blank" rel="noopener noreferrer">
        🚀 Open Telegram Bot
      </a>
    </div>

    <div class="stats-grid">
      <div class="stat-card">
        <div class="stat-label">Total Users</div>
        <div class="stat-value">{{ total_users }}</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Total Referrals</div>
        <div class="stat-value">{{ total_referrals }}</div>
      </div>
    </div>

    <div class="card">
      <div class="card-title">🏆 Referral Rank Leaderboard</div>
      {% if leaderboard %}
      <table>
        <thead>
          <tr>
            <th>Rank</th>
            <th>User ID</th>
            <th>Referrals</th>
          </tr>
        </thead>
        <tbody>
          {% for row in leaderboard %}
          <tr>
            <td><span class="rank-pill">#{{ row.rank }}</span></td>
            <td>{{ row.masked_id }}</td>
            <td><strong>{{ row.referrals }}</strong></td>
          </tr>
          {% endfor %}
        </tbody>
      </table>
      {% else %}
      <div class="empty">এখনো কোনো রেফারাল র‍্যাঙ্কিং ডেটা পাওয়া যায়নি।</div>
      {% endif %}
    </div>
  </div>
</body>
</html>
"""

@app.route("/")
def homepage():
    users_data = get_all_users_from_fb()
    total_users = len(users_data.keys())
    leaderboard = get_referral_leaderboard(users_data, limit=10)
    total_referrals = sum(
        1 for _, info in users_data.items()
        if isinstance(info, dict) and info.get("referred_by") is not None
    )
    bot_url = f"https://t.me/{BOT_USERNAME}" if BOT_USERNAME else "https://t.me"
    return render_template_string(
        HOMEPAGE_HTML,
        total_users=total_users,
        total_referrals=total_referrals,
        leaderboard=leaderboard,
        bot_url=bot_url,
    )

def run_flask():
    app.run(host=FLASK_HOST, port=FLASK_PORT, debug=False, use_reloader=False)

# ================= MAIN =================

def main():
    flask_thread = threading.Thread(target=run_flask, daemon=True)
    flask_thread.start()

    application = ApplicationBuilder().token(BOT_TOKEN).post_init(post_init).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CallbackQueryHandler(button_callback_handler))
    application.add_handler(MessageHandler(filters.CONTACT, contact_handler))
    application.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), handle_text_messages))
    application.add_handler(
        MessageHandler(filters.TEXT & filters.User(ADMIN_USER_ID) & filters.REPLY, admin_reply_support)
    )

    print(f"🤖 বট এবং Flask ওয়েব সার্ভার (http://localhost:{FLASK_PORT}) চালু হয়েছে...")
    application.run_polling()

if __name__ == "__main__":
    main()
