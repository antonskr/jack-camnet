"""Telegram source: phone -> account, avatar, username.

Needs telethon and a logged-in session:
  pip install telethon
  python3 -m dossier.login --session tg --api-id ... --api-hash ...
Without telethon the source is skipped, the rest keeps working.
"""
from .. import model

TRY_LIMIT = 3


def available():
    try:
        import telethon  # noqa: F401
        return True
    except ImportError:
        return False


def resolve(session, api_id, api_hash, digits):
    from telethon.sync import TelegramClient
    from telethon.tl.functions.contacts import ImportContactsRequest
    from telethon.tl.types import InputPhoneContact

    with TelegramClient(session, api_id, api_hash) as client:
        contact = InputPhoneContact(client_id=0, phone="+" + digits,
                                    first_name="dossier", last_name="probe")
        result = client(ImportContactsRequest([contact]))
        if not result.users:
            return None
        user = result.users[0]
        photo = None
        try:
            photo = client.download_profile_photo(user, file=bytes)
        except Exception:
            photo = None
        return {
            "id": user.id,
            "username": user.username or "",
            "name": " ".join(x for x in (user.first_name, user.last_name) if x),
            "photo": photo,
            "url": f"https://t.me/{user.username}" if user.username
                   else f"tg://user?id={user.id}",
        }


def run(dossier, session=None, api_id=None, api_hash=None):
    if not dossier.subject.phone:
        return
    if not available():
        dossier.add(model.MISS, "telethon не установлен, Telegram пропущен", "telegram")
        return
    if not (session and api_id and api_hash):
        dossier.add(model.MISS, "нет --tg-session/--tg-api-id/--tg-api-hash", "telegram")
        return
    try:
        found = resolve(session, api_id, api_hash, dossier.subject.phone)
    except Exception as e:
        dossier.add(model.ERROR, f"Telegram: {type(e).__name__}: {e}", "telegram")
        return
    if not found:
        dossier.add(model.MISS, "номер не привязан к Telegram", "telegram")
        return
    fact = dossier.add(model.MESSENGER, found["url"], "telegram", url=found["url"],
                       confidence=0.9, note=found["name"],
                       data={"username": found["username"], "uid": found["id"]})
    if found["name"]:
        dossier.add(model.NAME, found["name"], "telegram", confidence=0.5)
    if found["photo"]:
        fact.data["avatar"] = found["photo"]
