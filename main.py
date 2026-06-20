import logging
from telegram import Update, BotCommand
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    ChatMemberHandler, filters,
)
from database import init_db, TELEGRAM_TOKEN
from handlers import (
    cmd_start, cmd_help, cmd_reset, cmd_profile, cmd_email,
    handle_text, handle_document,
    cmd_pause, cmd_resume, cmd_stats, cmd_users,
    cmd_approve, cmd_reject, cmd_block, cmd_unblock,
    cmd_makeadmin, cmd_removeadmin, cmd_logs, cmd_broadcast,
    cmd_schedule, cmd_schedules, cmd_cancelschedule,
    cmd_setname, cmd_setpersona, cmd_adminlogin, cmd_adminhelp,
    on_chat_member, cmd_approvegroup, cmd_rejectgroup,
    cmd_groupai, run_scheduler,
)

logging.basicConfig(format="%(asctime)s | %(levelname)s | %(message)s", level=logging.INFO)


async def post_init(app: Application):
    await app.bot.set_my_commands([
        BotCommand("start",   "شروع"),
        BotCommand("help",    "راهنما"),
        BotCommand("reset",   "پاک کردن تاریخچه"),
        BotCommand("profile", "پروفایل من"),
        BotCommand("email",   "مرتب‌سازی ایمیل‌ها"),
    ])
    app.job_queue.run_repeating(run_scheduler, interval=60, first=10)


def main():
    import os
    os.makedirs("data", exist_ok=True)
    init_db()

    app = Application.builder().token(TELEGRAM_TOKEN).post_init(post_init).build()

    app.add_handler(CommandHandler("start",           cmd_start))
    app.add_handler(CommandHandler("help",            cmd_help))
    app.add_handler(CommandHandler("reset",           cmd_reset))
    app.add_handler(CommandHandler("profile",         cmd_profile))
    app.add_handler(CommandHandler("email",           cmd_email))
    app.add_handler(CommandHandler("pause",           cmd_pause))
    app.add_handler(CommandHandler("resume",          cmd_resume))
    app.add_handler(CommandHandler("stats",           cmd_stats))
    app.add_handler(CommandHandler("users",           cmd_users))
    app.add_handler(CommandHandler("approve",         cmd_approve))
    app.add_handler(CommandHandler("reject",          cmd_reject))
    app.add_handler(CommandHandler("block",           cmd_block))
    app.add_handler(CommandHandler("unblock",         cmd_unblock))
    app.add_handler(CommandHandler("makeadmin",       cmd_makeadmin))
    app.add_handler(CommandHandler("removeadmin",     cmd_removeadmin))
    app.add_handler(CommandHandler("logs",            cmd_logs))
    app.add_handler(CommandHandler("broadcast",       cmd_broadcast))
    app.add_handler(CommandHandler("schedule",        cmd_schedule))
    app.add_handler(CommandHandler("schedules",       cmd_schedules))
    app.add_handler(CommandHandler("cancelschedule",  cmd_cancelschedule))
    app.add_handler(CommandHandler("setname",         cmd_setname))
    app.add_handler(CommandHandler("setpersona",      cmd_setpersona))
    app.add_handler(CommandHandler("adminlogin",      cmd_adminlogin))
    app.add_handler(CommandHandler("adminhelp",       cmd_adminhelp))
    app.add_handler(CommandHandler("approvegroup",    cmd_approvegroup))
    app.add_handler(CommandHandler("rejectgroup",     cmd_rejectgroup))
    app.add_handler(CommandHandler("groupai",         cmd_groupai))
    app.add_handler(ChatMemberHandler(on_chat_member, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))

    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
