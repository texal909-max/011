import requests
from database import (
    GEMINI_API_KEY, BOT_PERSONA, SUPER_ADMIN_ID, ADMIN_PASSWORD,
    get_setting, add_message, get_history, get_user_profile,
    get_user, is_access_valid
)

OPENROUTER_API_KEY = GEMINI_API_KEY  # از همون متغیر استفاده می‌کنیم


def get_role(user_id):
    if user_id == SUPER_ADMIN_ID:
        return "superadmin"
    user = get_user(user_id)
    if not user:
        return "unknown"
    if user["status"] == "blocked":
        return "blocked"
    if user["role"] in ("admin", "superadmin"):
        return user["role"]
    if is_access_valid(user):
        return "approved"
    if user["status"] == "pending":
        return "pending"
    return "unknown"


def is_superadmin(user_id):
    return user_id == SUPER_ADMIN_ID


def is_admin(user_id):
    return get_role(user_id) in ("admin", "superadmin")


def is_approved(user_id):
    return get_role(user_id) in ("approved", "admin", "superadmin")


def is_bot_active():
    return get_setting("bot_active") == "1"


def build_system_prompt(user_id):
    persona = get_setting("bot_persona") or BOT_PERSONA
    bot_name = get_setting("bot_name") or "011"
    profile = get_user_profile(user_id)
    profile_text = ""
    if profile:
        parts = []
        if profile.get("name"):      parts.append(f"اسم کاربر: {profile['name']}")
        if profile.get("interests"): parts.append(f"علایق: {profile['interests']}")
        if profile.get("note"):      parts.append(f"نکته: {profile['note']}")
        if parts:
            profile_text = "\n\nاطلاعات کاربر:\n" + "\n".join(parts)
    return f"اسم تو «{bot_name}» است.\n{persona}{profile_text}"


def ask_ai(user_id, chat_id, user_message, save=True):
    history = get_history(user_id, chat_id)

    messages = [{"role": "system", "content": build_system_prompt(user_id)}]
    for msg in history:
        messages.append({"role": msg["role"], "content": msg["content"]})
    messages.append({"role": "user", "content": user_message})

    try:
        response = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": "meta-llama/llama-3.1-8b-instruct:free",
                "messages": messages,
                "max_tokens": 2048,
            },
            timeout=30
        )
        data = response.json()
        reply = data["choices"][0]["message"]["content"]

        if save:
            add_message(user_id, chat_id, "user", user_message)
            add_message(user_id, chat_id, "assistant", reply)
        return reply

    except Exception as e:
        return f"⚠️ خطا: {str(e)[:150]}"


def extract_text(file_bytes, filename):
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    text_exts = {"txt","csv","md","json","xml","log","yaml","yml","ini","cfg","py","js","html","css","sql"}
    if ext not in text_exts and ext != "":
        return None
    for enc in ("utf-8", "utf-8-sig", "windows-1256", "latin-1"):
        try:
            return file_bytes.decode(enc)
        except Exception:
            continue
    return None
