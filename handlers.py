import json
import time
from datetime import datetime, timedelta
from telegram import Update, ChatMemberUpdated
from telegram.ext import ContextTypes

from database import (
    upsert_user, get_user, set_user_status, set_user_role, set_access_until,
    get_all_users, get_user_logs, get_setting, set_setting,
    clear_history, get_user_profile, set_user_profile,
    add_group, remove_group, set_group_ai,
    add_scheduled, get_all_scheduled, deactivate_scheduled,
    SUPER_ADMIN_ID, ADMIN_PASSWORD, MAX_FILE_CHARS
)
from ai import ask_ai, extract_text, is_approved, is_admin, is_superadmin, is_bot_active, get_role

_last_msg = {}
_pending_groups = {}
RATE_SEC = 3


def check_rate(user_id):
    now = time.time()
    if now - _last_msg.get(user_id, 0) < RATE_SEC:
        return False
    _last_msg[user_id] = now
    return True


# ══════════════════════════════════════════════════════
# دستورات کاربر
# ══════════════════════════════════════════════════════

async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    upsert_user(user.id, user.username, user.full_name)
    role = get_role(user.id)

    if role == "superadmin":
        await update.message.reply_text(f"سلام {user.first_name}! 👋\nخوش اومدی سوپر ادمین.\n/adminhelp برای راهنما")
        return
    if role == "blocked":
        await update.message.reply_text("⛔ دسترسی شما مسدود شده.")
        return
    if role in ("approved", "admin"):
        bot_name = get_setting("bot_name") or "011"
        await update.message.reply_text(f"سلام {user.first_name}! 👋\nمن {bot_name} هستم.\nهر سوالی داری بپرس یا فایل بفرست.\n/help راهنما")
        return

    db_user = get_user(user.id)
    if db_user and db_user["status"] == "pending":
        await update.message.reply_text("⏳ درخواستت قبلاً ارسال شده، منتظر تأیید باش.")
        return

    try:
        await ctx.bot.send_message(SUPER_ADMIN_ID,
            f"🔔 *درخواست دسترسی*\nنام: {user.full_name}\nیوزر: @{user.username or 'ندارد'}\nآیدی: `{user.id}`\n\n✅ /approve {user.id}\n❌ /reject {user.id}",
            parse_mode="Markdown")
    except Exception:
        pass

    set_user_status(user.id, "pending")
    await update.message.reply_text("👋 سلام!\nدرخواست دسترسی ارسال شد. بعد از تأیید می‌تونی استفاده کنی ⏳")


async def cmd_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_approved(update.effective_user.id):
        return
    await update.message.reply_text(
        "📖 *راهنما*\n\n"
        "💬 هر پیامی بفرست جواب میدم\n"
        "📄 فایل متنی بفرست تحلیلش می‌کنم\n"
        "📧 /email برای مرتب‌سازی ایمیل‌ها\n\n"
        "/reset — پاک کردن تاریخچه\n"
        "/profile — پروفایل من",
        parse_mode="Markdown")


async def cmd_reset(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_approved(update.effective_user.id):
        return
    clear_history(update.effective_user.id, update.effective_chat.id)
    await update.message.reply_text("🗑 تاریخچه پاک شد!")


async def cmd_profile(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_approved(update.effective_user.id):
        return
    uid = update.effective_user.id
    profile = get_user_profile(uid)
    args = ctx.args

    if not args:
        await update.message.reply_text(
            f"👤 *پروفایل:*\nاسم: {profile.get('name','—')}\nعلایق: {profile.get('interests','—')}\nیادداشت: {profile.get('note','—')}\n\n"
            "/profile name <اسم>\n/profile interests <علایق>\n/profile note <یادداشت>",
            parse_mode="Markdown")
        return

    field = args[0].lower()
    if field not in ("name", "interests", "note"):
        await update.message.reply_text("فیلد نامعتبر. از name، interests یا note استفاده کن.")
        return
    value = " ".join(args[1:])
    if not value:
        await update.message.reply_text(f"مقدار {field} رو بنویس.")
        return
    profile[field] = value
    set_user_profile(uid, profile)
    await update.message.reply_text("✅ پروفایل به‌روز شد.")


async def cmd_email(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_approved(update.effective_user.id):
        return
    if not ctx.args:
        await update.message.reply_text(
            "📧 *مرتب‌سازی ایمیل‌ها*\n\nمثال:\n`/email ali@gmail.com 1234 work@outlook.com abcd`",
            parse_mode="Markdown")
        return
    raw = " ".join(ctx.args)
    await ctx.bot.send_chat_action(update.effective_chat.id, "typing")
    prompt = (f"این لیست ایمیل و رمز رو دسته‌بندی کن:\n{raw}\n\n"
              "فرمت خروجی:\n📧 Gmail:\n• ایمیل : رمز\n\n📨 Outlook:\n• ایمیل : رمز\n\n📬 Yahoo:\n• ایمیل : رمز\n\n🔵 سایر:\n• ایمیل : رمز\n\nفقط دسته‌هایی که ایمیل دارن رو بیار.")
    reply = ask_ai(update.effective_user.id, update.effective_chat.id, prompt)
    await update.message.reply_text(reply)


async def handle_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat = update.effective_chat

    if chat.type in ("group", "supergroup"):
        bot_username = (await ctx.bot.get_me()).username
        text = update.message.text or ""
        if f"@{bot_username}" not in text:
            return
        text = text.replace(f"@{bot_username}", "").strip()
    else:
        text = update.message.text

    if not is_approved(user.id):
        await update.message.reply_text("⏳ دسترسی شما هنوز تأیید نشده.")
        return
    if not is_bot_active():
        await update.message.reply_text("⏸ ربات موقتاً در دسترس نیست.")
        return
    if not check_rate(user.id):
        await update.message.reply_text("کمی صبر کن... ⏳")
        return

    await ctx.bot.send_chat_action(chat.id, "typing")
    reply = ask_ai(user.id, chat.id, text)
    await update.message.reply_text(reply)


async def handle_document(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat = update.effective_chat

    if not is_approved(user.id):
        await update.message.reply_text("⏳ دسترسی شما تأیید نشده.")
        return
    if not is_bot_active():
        await update.message.reply_text("⏸ ربات موقتاً در دسترس نیست.")
        return

    doc = update.message.document
    caption = update.message.caption or ""
    await ctx.bot.send_chat_action(chat.id, "typing")

    try:
        file = await doc.get_file()
        file_bytes = bytes(await file.download_as_bytearray())
    except Exception:
        await update.message.reply_text("⚠️ خطا در دریافت فایل.")
        return

    text_content = extract_text(file_bytes, doc.file_name or "file")
    if text_content is None:
        await update.message.reply_text("⚠️ این نوع فایل پشتیبانی نمی‌شه. فایل متنی بفرست.")
        return
    if not text_content.strip():
        await update.message.reply_text("⚠️ فایل خالیه.")
        return

    truncated = len(text_content) > MAX_FILE_CHARS
    preview = text_content[:MAX_FILE_CHARS]
    prompt = f"فایل «{doc.file_name}»:\n\n```\n{preview}\n```"
    if truncated:
        prompt += f"\n_(فقط {MAX_FILE_CHARS} کاراکتر اول)_"
    prompt += f"\n\n{caption}" if caption else "\n\nبررسی کن و خلاصه بده."

    reply = ask_ai(user.id, chat.id, prompt)
    await update.message.reply_text(reply)


# ══════════════════════════════════════════════════════
# دستورات ادمین
# ══════════════════════════════════════════════════════

async def cmd_pause(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_superadmin(update.effective_user.id): return
    set_setting("bot_active", "0")
    await update.message.reply_text("⏸ ربات خاموش شد.")


async def cmd_resume(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_superadmin(update.effective_user.id): return
    set_setting("bot_active", "1")
    await update.message.reply_text("▶️ ربات روشن شد.")


async def cmd_stats(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): return
    all_users = get_all_users()
    approved = sum(1 for u in all_users if u["status"] == "approved")
    pending  = sum(1 for u in all_users if u["status"] == "pending")
    blocked  = sum(1 for u in all_users if u["status"] == "blocked")
    status   = "✅ روشن" if is_bot_active() else "⏸ خاموش"
    await update.message.reply_text(
        f"📊 *آمار*\nوضعیت: {status}\n\nکل: {len(all_users)}\n✅ تأیید: {approved}\n⏳ انتظار: {pending}\n🚫 بلاک: {blocked}",
        parse_mode="Markdown")


async def cmd_users(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): return
    users = get_all_users()
    if not users:
        await update.message.reply_text("هنوز کاربری نیست.")
        return
    lines = ["👥 *کاربران:*\n"]
    for u in users:
        icon = {"approved":"✅","pending":"⏳","blocked":"🚫"}.get(u["status"],"❓")
        role = " 👑" if u["role"] == "admin" else ""
        lines.append(f"{icon} `{u['user_id']}` — {u['full_name'] or u['username'] or 'ناشناس'}{role}")
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


async def cmd_approve(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): return
    if not ctx.args:
        await update.message.reply_text("استفاده: /approve <id> [روز]")
        return
    try: uid = int(ctx.args[0])
    except: await update.message.reply_text("آیدی نامعتبر."); return
    days = int(ctx.args[1]) if len(ctx.args) > 1 else None
    set_user_status(uid, "approved")
    if days:
        set_access_until(uid, (datetime.now()+timedelta(days=days)).isoformat())
        msg = f"✅ کاربر {uid} تأیید شد — {days} روز."
    else:
        set_access_until(uid, None)
        msg = f"✅ کاربر {uid} تأیید شد — نامحدود."
    await update.message.reply_text(msg)
    try: await ctx.bot.send_message(uid, "✅ دسترسی شما تأیید شد! شروع کنید.")
    except: pass


async def cmd_reject(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): return
    if not ctx.args: await update.message.reply_text("استفاده: /reject <id>"); return
    try: uid = int(ctx.args[0])
    except: await update.message.reply_text("آیدی نامعتبر."); return
    set_user_status(uid, "blocked")
    await update.message.reply_text(f"🚫 کاربر {uid} رد شد.")
    try: await ctx.bot.send_message(uid, "❌ درخواست دسترسی شما تأیید نشد.")
    except: pass


async def cmd_block(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): return
    if not ctx.args: await update.message.reply_text("استفاده: /block <id>"); return
    try: uid = int(ctx.args[0])
    except: await update.message.reply_text("آیدی نامعتبر."); return
    set_user_status(uid, "blocked")
    await update.message.reply_text(f"🚫 کاربر {uid} بلاک شد.")


async def cmd_unblock(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): return
    if not ctx.args: await update.message.reply_text("استفاده: /unblock <id>"); return
    try: uid = int(ctx.args[0])
    except: await update.message.reply_text("آیدی نامعتبر."); return
    set_user_status(uid, "approved")
    await update.message.reply_text(f"✅ کاربر {uid} آنبلاک شد.")


async def cmd_makeadmin(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_superadmin(update.effective_user.id): return
    if not ctx.args: await update.message.reply_text("استفاده: /makeadmin <id>"); return
    try: uid = int(ctx.args[0])
    except: await update.message.reply_text("آیدی نامعتبر."); return
    set_user_role(uid, "admin"); set_user_status(uid, "approved")
    await update.message.reply_text(f"👑 کاربر {uid} ادمین شد.")
    try: await ctx.bot.send_message(uid, "👑 شما ادمین شدید!")
    except: pass


async def cmd_removeadmin(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_superadmin(update.effective_user.id): return
    if not ctx.args: await update.message.reply_text("استفاده: /removeadmin <id>"); return
    try: uid = int(ctx.args[0])
    except: await update.message.reply_text("آیدی نامعتبر."); return
    set_user_role(uid, "user")
    await update.message.reply_text(f"✅ ادمین {uid} حذف شد.")


async def cmd_logs(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): return
    if not ctx.args: await update.message.reply_text("استفاده: /logs <id>"); return
    try: uid = int(ctx.args[0])
    except: await update.message.reply_text("آیدی نامعتبر."); return
    logs = get_user_logs(uid)
    if not logs: await update.message.reply_text("مکالمه‌ای نیست."); return
    lines = [f"📋 *مکالمات {uid}:*\n"]
    for m in logs:
        icon = "👤" if m["role"] == "user" else "🤖"
        text = m["content"][:80] + ("..." if len(m["content"]) > 80 else "")
        lines.append(f"{icon} {text}")
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


async def cmd_broadcast(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): return
    if not ctx.args: await update.message.reply_text("استفاده: /broadcast <پیام>"); return
    message = " ".join(ctx.args)
    users = get_all_users(status="approved")
    sent = failed = 0
    for u in users:
        try: await ctx.bot.send_message(u["user_id"], f"📢 {message}"); sent += 1
        except: failed += 1
    await update.message.reply_text(f"📢 ارسال شد: {sent} | ناموفق: {failed}")


async def cmd_schedule(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): return
    if not ctx.args or len(ctx.args) < 3:
        await update.message.reply_text(
            "استفاده:\n/schedule <id|all> <YYYY-MM-DD> <HH:MM> <پیام>\n"
            "/schedule <id|all> daily <HH:MM> <پیام>\n"
            "/schedule <id|all> weekly <HH:MM> <روزها> <پیام>")
        return
    target = ctx.args[0]
    targets = [u["user_id"] for u in get_all_users("approved")] if target == "all" else [int(target)]
    if ctx.args[1] == "daily":
        rt = ctx.args[2]; msg = " ".join(ctx.args[3:])
        add_scheduled(targets, msg, f"{datetime.now().strftime('%Y-%m-%d')}T{rt}:00", "daily", rt)
        await update.message.reply_text(f"⏰ روزانه ساعت {rt}")
    elif ctx.args[1] == "weekly":
        rt = ctx.args[2]; days = [int(d) for d in ctx.args[3].split(",")]; msg = " ".join(ctx.args[4:])
        add_scheduled(targets, msg, f"{datetime.now().strftime('%Y-%m-%d')}T{rt}:00", "weekly", rt, days)
        await update.message.reply_text(f"⏰ هفتگی ساعت {rt}")
    else:
        date = ctx.args[1]; t = ctx.args[2]; msg = " ".join(ctx.args[3:])
        add_scheduled(targets, msg, f"{date}T{t}:00")
        await update.message.reply_text(f"⏰ {date} ساعت {t}")


async def cmd_schedules(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): return
    items = get_all_scheduled()
    if not items: await update.message.reply_text("هیچ زمان‌بندی‌ای نیست."); return
    lines = ["⏰ *زمان‌بندی‌ها:*\n"]
    for i in items:
        lines.append(f"🆔`{i['id']}` | {i['repeat']} | {i['send_at'][:16]}\n{i['message'][:40]}\n")
    lines.append("لغو: /cancelschedule <id>")
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


async def cmd_cancelschedule(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): return
    if not ctx.args: await update.message.reply_text("استفاده: /cancelschedule <id>"); return
    try: sid = int(ctx.args[0])
    except: await update.message.reply_text("آیدی نامعتبر."); return
    deactivate_scheduled(sid)
    await update.message.reply_text(f"✅ زمان‌بندی {sid} لغو شد.")


async def cmd_setname(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_superadmin(update.effective_user.id): return
    if not ctx.args: await update.message.reply_text("استفاده: /setname <اسم>"); return
    name = " ".join(ctx.args); set_setting("bot_name", name)
    await update.message.reply_text(f"✅ اسم ربات: «{name}»")


async def cmd_setpersona(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_superadmin(update.effective_user.id): return
    if not ctx.args:
        await update.message.reply_text(f"پرسونای فعلی:\n{get_setting('bot_persona') or '(پیش‌فرض)'}\n\n/setpersona <متن>")
        return
    set_setting("bot_persona", " ".join(ctx.args))
    await update.message.reply_text("✅ شخصیت ربات آپدیت شد.")


async def cmd_adminlogin(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not ctx.args: await update.message.reply_text("استفاده: /adminlogin <رمز>"); return
    if ctx.args[0] == ADMIN_PASSWORD:
        uid = update.effective_user.id
        set_user_role(uid, "admin"); set_user_status(uid, "approved")
        await update.message.reply_text("👑 ادمین شدید!")
        try:
            u = update.effective_user
            await ctx.bot.send_message(SUPER_ADMIN_ID, f"⚠️ {u.full_name} (`{uid}`) با رمز ادمین شد.", parse_mode="Markdown")
        except: pass
    else:
        await update.message.reply_text("❌ رمز اشتباه.")


async def cmd_adminhelp(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): return
    await update.message.reply_text(
        "👑 *دستورات ادمین:*\n\n"
        "/pause — خاموش\n/resume — روشن\n/stats — آمار\n/users — کاربران\n"
        "/approve <id> [روز]\n/reject <id>\n/block <id>\n/unblock <id>\n/logs <id>\n"
        "/broadcast <پیام>\n/schedule ...\n/schedules\n/cancelschedule <id>\n"
        "/makeadmin <id>\n/removeadmin <id>\n"
        "/setname <اسم>\n/setpersona <متن>\n/adminlogin <رمز>\n"
        "/approvegroup <id>\n/rejectgroup <id>\n/groupai on|off",
        parse_mode="Markdown")


# ══════════════════════════════════════════════════════
# مدیریت گروه
# ══════════════════════════════════════════════════════

async def on_chat_member(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    result: ChatMemberUpdated = update.my_chat_member
    if not result: return
    chat = result.chat
    new_status = result.new_chat_member.status
    added_by = result.from_user

    if new_status in ("member", "administrator"):
        if is_superadmin(added_by.id):
            add_group(chat.id, chat.title)
            try: await ctx.bot.send_message(chat.id, "سلام! 👋 آماده‌ام. برای صحبت منشن کنید.")
            except: pass
        else:
            _pending_groups[chat.id] = {"chat_id": chat.id, "title": chat.title, "by_id": added_by.id, "by_name": added_by.full_name}
            try:
                await ctx.bot.send_message(SUPER_ADMIN_ID,
                    f"🔔 *درخواست گروه*\nگروه: {chat.title}\nآیدی: `{chat.id}`\nتوسط: {added_by.full_name}\n\n✅ /approvegroup {chat.id}\n❌ /rejectgroup {chat.id}",
                    parse_mode="Markdown")
            except: pass
            try: await ctx.bot.send_message(chat.id, "⏳ در انتظار تأیید ادمین...")
            except: pass
    elif new_status in ("left", "kicked"):
        remove_group(chat.id)


async def cmd_approvegroup(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_superadmin(update.effective_user.id): return
    if not ctx.args: await update.message.reply_text("استفاده: /approvegroup <id>"); return
    try: chat_id = int(ctx.args[0])
    except: await update.message.reply_text("آیدی نامعتبر."); return
    pending = _pending_groups.pop(chat_id, None)
    title = pending["title"] if pending else f"گروه {chat_id}"
    add_group(chat_id, title)
    await update.message.reply_text(f"✅ گروه «{title}» تأیید شد.")
    try: await ctx.bot.send_message(chat_id, "✅ تأیید شد! برای صحبت منشن کنید.")
    except: pass


async def cmd_rejectgroup(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_superadmin(update.effective_user.id): return
    if not ctx.args: await update.message.reply_text("استفاده: /rejectgroup <id>"); return
    try: chat_id = int(ctx.args[0])
    except: await update.message.reply_text("آیدی نامعتبر."); return
    _pending_groups.pop(chat_id, None)
    await update.message.reply_text(f"🚫 گروه {chat_id} رد شد.")
    try: await ctx.bot.send_message(chat_id, "❌ دسترسی تأیید نشد."); await ctx.bot.leave_chat(chat_id)
    except: pass


async def cmd_groupai(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): return
    chat = update.effective_chat
    if chat.type not in ("group", "supergroup"):
        await update.message.reply_text("فقط در گروه کار می‌کنه.")
        return
    if not ctx.args: await update.message.reply_text("استفاده: /groupai on|off"); return
    enabled = ctx.args[0].lower() == "on"
    set_group_ai(chat.id, enabled)
    await update.message.reply_text(f"AI {'✅ روشن' if enabled else '⏸ خاموش'} شد.")


# ══════════════════════════════════════════════════════
# زمان‌بند
# ══════════════════════════════════════════════════════

async def run_scheduler(ctx: ContextTypes.DEFAULT_TYPE):
    from database import get_pending_scheduled, update_scheduled_time, deactivate_scheduled
    items = get_pending_scheduled()
    for item in items:
        targets = json.loads(item["targets"])
        for chat_id in targets:
            try: await ctx.bot.send_message(chat_id, item["message"])
            except: pass
        if item["repeat"] == "once":
            deactivate_scheduled(item["id"])
        elif item["repeat"] == "daily":
            rt = item["repeat_time"]
            next_send = (datetime.now()+timedelta(days=1)).strftime(f"%Y-%m-%dT{rt}:00")
            update_scheduled_time(item["id"], next_send)
        elif item["repeat"] == "weekly":
            rt = item["repeat_time"]
            next_send = (datetime.now()+timedelta(days=7)).strftime(f"%Y-%m-%dT{rt}:00")
            update_scheduled_time(item["id"], next_send)
