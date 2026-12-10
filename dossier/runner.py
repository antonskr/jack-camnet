"""Run orchestration shared by the CLI and the web UI.

A run owns its dossier, its progress log and its cancellation flag.
Nobody blocks on it: consumers read events by index.
"""
import json
import os
import threading
import time
import uuid

from . import defcodes, model, phone as phonelib, report, score
from .model import Dossier, Subject
from .net import Transport
from .sources import SOURCES

NET_MODES = ("auto", "direct", "translate", "allorigins", "jina", "proxy")
MAX_PHOTO = 8 * 1024 * 1024


class ConfigError(ValueError):
    pass


class Config:
    def __init__(self, phone="", photo="", name="", city="", sources=None,
                 vk_token="", tg_session="", tg_api_id="", tg_api_hash="",
                 net="auto", proxy="", timeout=30.0, cache=True):
        self.phone = phone
        self.photo = photo
        self.name = name.strip()
        self.city = city.strip()
        self.sources = sources or ["phone", "yandex", "vk"]
        self.vk_token = vk_token.strip()
        self.tg_session = tg_session
        self.tg_api_id = tg_api_id
        self.tg_api_hash = tg_api_hash
        self.net = net
        self.proxy = proxy
        self.timeout = max(5.0, min(float(timeout), 120.0))
        self.cache = cache

    @classmethod
    def from_payload(cls, payload, upload_dir=".cache/uploads"):
        if not isinstance(payload, dict):
            raise ConfigError("ожидался объект")
        phone = ""
        if payload.get("phone"):
            try:
                phone = phonelib.normalize(str(payload["phone"]))
            except phonelib.PhoneError as e:
                raise ConfigError(str(e))
        photo = save_photo(payload.get("photo_data"), payload.get("photo_name"),
                           upload_dir)
        if not any((phone, photo, payload.get("name"))):
            raise ConfigError("нужен номер, фото или имя")
        sources = payload.get("sources") or ["phone", "yandex", "vk"]
        unknown = [s for s in sources if s not in SOURCES]
        if unknown:
            raise ConfigError("неизвестные источники: " + ", ".join(unknown))
        net = payload.get("net") or "auto"
        if net not in NET_MODES:
            raise ConfigError("неизвестный режим сети")
        if net == "proxy" and not payload.get("proxy"):
            raise ConfigError("для режима proxy нужен адрес прокси")
        try:
            timeout = float(payload.get("timeout") or 30)
        except (TypeError, ValueError):
            raise ConfigError("таймаут должен быть числом")
        cfg = cls(phone=phone, photo=photo, name=payload.get("name") or "",
                  city=payload.get("city") or "", sources=list(sources),
                  vk_token=payload.get("vk_token") or os.environ.get("VK_TOKEN", ""),
                  tg_session=payload.get("tg_session") or os.environ.get("TG_SESSION", ""),
                  tg_api_id=str(payload.get("tg_api_id") or os.environ.get("TG_API_ID", "")),
                  tg_api_hash=payload.get("tg_api_hash") or os.environ.get("TG_API_HASH", ""),
                  net=net, proxy=payload.get("proxy") or "", timeout=timeout,
                  cache=not payload.get("no_cache"))
        cfg.check()
        return cfg

    def check(self):
        if "vk" in self.sources and not self.vk_token:
            raise ConfigError("VK выбран, но токен не задан")
        if "telegram" in self.sources and not (
                self.tg_session and self.tg_api_id and self.tg_api_hash):
            raise ConfigError("Telegram выбран, но нет сессии и api-ключей")
        if "yandex" in self.sources and not self.photo:
            raise ConfigError("поиск по фото выбран, но фото нет")
        if "phone" in self.sources and not self.phone:
            self.sources.remove("phone")


def save_photo(data_url, name, upload_dir):
    """Store a data:image/... base64 payload, return the file path."""
    if not data_url:
        return ""
    raw = data_url.split(",", 1)[-1]
    import base64
    try:
        blob = base64.b64decode(raw, validate=True)
    except (ValueError, TypeError):
        raise ConfigError("фото не читается")
    if len(blob) > MAX_PHOTO:
        raise ConfigError("фото больше 8 МБ")
    ext = "png" if "png" in data_url[:40] else "jpg"
    name = f"{uuid.uuid4().hex[:12]}.{ext}"
    os.makedirs(upload_dir, exist_ok=True)
    with open(os.path.join(upload_dir, name), "wb") as f:
        f.write(blob)
    return os.path.join(upload_dir, name)


class Run:
    def __init__(self, config, store_dir=".cache/runs"):
        self.id = "r" + uuid.uuid4().hex[:10]
        self.config = config
        self.store_dir = store_dir
        self.created = time.time()
        self.status = "new"
        self.subject = Subject(phone=config.phone, photo=config.photo,
                               name=config.name, city=config.city)
        self.dossier = Dossier(self.subject)
        self.events = []
        self.cond = threading.Condition()
        self.cancelled = False
        self.thread = None

    def emit(self, kind, **data):
        event = {"kind": kind, "ts": time.time(), **data}
        with self.cond:
            self.events.append(event)
            self.cond.notify_all()
        return event

    def follow(self, index=0, timeout=30):
        """Yield events from index onwards, blocking until more appear."""
        while True:
            with self.cond:
                if index >= len(self.events):
                    if self._finished():
                        return
                    self.cond.wait(timeout)
                    if index >= len(self.events) and self._finished():
                        return
                batch = self.events[index:]
                index = len(self.events)
            for event in batch:
                yield event

    def _finished(self):
        return any(e["kind"] == "end" for e in self.events)

    def snapshot(self):
        ranked = score.rank(self.dossier.facts, self.dossier)
        return {
            "id": self.id,
            "status": self.status,
            "created": self.created,
            "subject": {"phone": self.subject.phone, "name": self.subject.name,
                        "city": self.subject.city,
                        "photo": bool(self.subject.photo)},
            "profiles": [{"score": round(v, 1), "verdict": score.verdict(v),
                          "fact": vars(f)} for v, f in ranked],
            "pressure": [{"label": label, "fact": vars(f)}
                         for label, f in self.dossier.pressure()],
            "facts": [vars(f) for f in self.dossier.facts],
            "counts": {"facts": len(self.dossier.facts),
                       "profiles": len(ranked),
                       "sources": len(self.config.sources)},
            "cancelled": self.cancelled,
        }

    def cancel(self):
        if self.status != "running":
            return False
        self.cancelled = True
        self.emit("log", level="warn", text="остановка после текущего шага")
        return True

    def start(self):
        if self.thread and self.thread.is_alive():
            return self
        self.status = "running"
        self.thread = threading.Thread(target=self._work, daemon=True)
        self.thread.start()
        return self

    def _work(self):
        transport = Transport(mode=self.config.net, proxy=self.config.proxy,
                              timeout=self.config.timeout,
                              cache_dir=".cache" if self.config.cache else "")
        from .sources.vk import Vk
        vk_client = Vk(transport, self.config.vk_token)
        try:
            for name in self.config.sources:
                if self.cancelled:
                    break
                self.emit("source_start", name=name, title=SOURCES[name][0])
                before = len(self.dossier.facts)
                self._run_source(name, transport, vk_client)
                self.emit("source_done", name=name,
                          added=len(self.dossier.facts) - before,
                          total=len(self.dossier.facts))
            if self.cancelled:
                self.status = "cancelled"
            else:
                self.status = "done"
        except Exception as e:  # noqa: BLE001 - the run must always finish
            self.dossier.add(model.ERROR, f"прогон упал: {type(e).__name__}: {e}",
                             "runner")
            self.status = "failed"
        finally:
            if transport.stats:
                self.emit("log", level="info",
                          text="запросы: " + ", ".join(
                              f"{k}={v}" for k, v in transport.stats.items()))
            self._store()
            self.emit("end", status=self.status,
                      facts=len(self.dossier.facts))

    def _run_source(self, name, transport, vk_client):
        from .sources import telegram, vk, yandex
        try:
            if name == "phone":
                info = defcodes.lookup(self.subject.phone)
                if info.get("city"):
                    self.dossier.add(model.REGION, info["city"], "паспорт номера",
                                     confidence=0.55, note="регион выдачи блока")
                if info.get("operator"):
                    self.dossier.add(model.OPERATOR, info["operator"],
                                     "паспорт номера", confidence=0.5)
                if not info:
                    self.dossier.add(model.MISS, "префикс не в таблице",
                                     "паспорт номера")
            elif name == "vk":
                vk.run(self.dossier, vk_client)
            elif name == "telegram":
                telegram.run(self.dossier, self.config.tg_session,
                             self.config.tg_api_id, self.config.tg_api_hash)
            elif name == "yandex":
                yandex.run(self.dossier, transport)
        except Exception as e:  # noqa: BLE001 - one source may not kill the run
            self.dossier.add(model.ERROR, f"{name}: {type(e).__name__}: {e}", name)

    def _store(self):
        try:
            os.makedirs(self.store_dir, exist_ok=True)
            path = os.path.join(self.store_dir, self.id + ".json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self.snapshot(), f, ensure_ascii=False, default=str)
        except OSError:
            pass

    def html(self):
        return report.render_html(self.dossier)

    def json(self):
        return report.render_json(self.dossier)
