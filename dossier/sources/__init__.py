"""Source registry. Each source is a module with run(dossier, ...)."""
from . import telegram, vk, yandex

SOURCES = {
    "phone": ("паспорт номера: регион и оператор", None),
    "telegram": ("аккаунт Telegram по номеру", telegram),
    "vk": ("профиль VK по номеру, поиск по имени, окружение", vk),
    "yandex": ("обратный поиск по фото", yandex),
}

ORDER = ("phone", "telegram", "yandex", "vk")


def by_name(names):
    out = []
    for name in names:
        if name not in SOURCES:
            raise KeyError(f"неизвестный источник: {name}")
        out.append(name)
    return out
