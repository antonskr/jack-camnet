"""VK API source: phone -> profile, profile -> entourage.

Works with a user token (scope: friends, phone). The `phone` lookup needs
a user token, a service token is enough only for search and profiles.
"""
import time
import urllib.parse

from .. import defcodes, model, score
from ..net import TransportError

API = "https://api.vk.com/method/"
VER = "5.199"
PROFILE_FIELDS = ("city,bdate,career,relation,counters,photo_max_orig,"
                  "contacts,site,about,last_seen,sex,domain")


class VkError(Exception):
    def __init__(self, method, code, msg):
        super().__init__(f"{method}: [{code}] {msg}")
        self.method = method
        self.code = code


class Captcha(VkError):
    pass


class Vk:
    def __init__(self, transport, token):
        self.transport = transport
        self.token = token
        self.calls = 0

    def call(self, method, **params):
        if not self.token:
            raise VkError(method, 5, "нужен --vk-token")
        params.update(access_token=self.token, v=VER)
        url = API + method + "?" + urllib.parse.urlencode(params)
        self.calls += 1
        resp = self.transport.fetch(url, via="translate")
        try:
            payload = resp.json()
        except ValueError:
            raise VkError(method, resp.status, resp.text[:120])
        if "error" in payload:
            err = payload["error"]
            code = err.get("error_code", 0)
            klass = Captcha if code == 14 else VkError
            raise klass(method, code, err.get("error_msg", ""))
        time.sleep(0.34)
        return payload.get("response")

    def by_phone(self, digits):
        rows = self.call("users.get", phone=digits, fields=PROFILE_FIELDS) or []
        return rows[0] if rows else None

    def search(self, query, city_id=None, birth_day=None, birth_month=None,
               birth_year=None, count=20):
        params = {"q": query, "count": count, "fields": PROFILE_FIELDS}
        if city_id:
            params["city"] = city_id
        if birth_day and birth_month:
            params["birth_day"] = birth_day
            params["birth_month"] = birth_month
        if birth_year:
            params["birth_year"] = birth_year
        return self.call("users.search", **params) or []

    def profile(self, uid):
        rows = self.call("users.get", user_ids=uid, fields=PROFILE_FIELDS) or []
        return rows[0] if rows else None

    def friends(self, uid, limit=1000):
        data = self.call("friends.get", user_id=uid, fields="city,bdate,relation,sex",
                         count=min(limit, 1000)) or {}
        return data.get("items", []) if isinstance(data, dict) else []

    def groups(self, uid):
        data = self.call("groups.get", user_id=uid, extended=1, count=30) or {}
        return data.get("items", []) if isinstance(data, dict) else []


def full_name(u):
    return " ".join(x for x in (u.get("first_name"), u.get("last_name")) if x)


def city_name(u):
    return ((u.get("city") or {}).get("title") or "")


def profile_fact(vk, row):
    uid = row.get("id")
    return model.Fact(
        kind=model.PROFILE,
        value=f"https://vk.com/{row.get('domain') or 'id' + str(uid)}",
        source="vk",
        url=f"https://vk.com/{row.get('domain') or 'id' + str(uid)}",
        confidence=0.6,
        note=full_name(row),
        data={"uid": uid, "name": full_name(row), "city": city_name(row),
              "age": age(row), "phone": (row.get("mobile_phone") or "").strip(),
              "operator": ""},
    )


def age(row):
    bdate = (row.get("bdate") or "").split(".")
    if len(bdate) == 3:
        try:
            return 2026 - int(bdate[2])
        except ValueError:
            return None
    return None


def add_profile(dossier, vk, row, kind=model.PROFILE):
    if not row or row.get("id") in (None, 0):
        return None
    fact = profile_fact(vk, row)
    fact.kind = kind
    if kind == model.PHOTO_MATCH:
        fact.confidence = 0.75
    dossier.add(fact.kind, fact.value, fact.source, url=fact.url,
                confidence=fact.confidence, note=fact.note, data=fact.data)
    name = fact.data["name"]
    if name:
        dossier.add(model.NAME, name, "vk", url=fact.url, confidence=0.4)
    city = fact.data["city"]
    if city and not dossier.subject.city:
        dossier.add(model.CITY, city, "vk", url=fact.url, confidence=0.3)
    career = row.get("career") or []
    if career:
        last = career[0]
        label = ", ".join(x for x in (last.get("company"), last.get("position")) if x)
        if label:
            dossier.add(model.WORK, label, "vk", url=fact.url, confidence=0.5)
    if dossier.of(model.SPOUSE) or not row.get("id"):
        return fact
    return fact


def add_entourage(dossier, vk, fact, friend_limit=200):
    """Wife/partner guess and strongest friends for the found profile."""
    uid = fact.data.get("uid")
    if not uid:
        return
    me = vk.profile(uid) or {}
    try:
        friends = vk.friends(uid, limit=friend_limit)
    except (VkError, TransportError):
        friends = []
    surname = (me.get("last_name") or "").lower()
    sex = me.get("sex")
    for f in friends:
        name = full_name(f)
        if not name:
            continue
        married = f.get("relation") in (3, 4)
        same = surname and (f.get("last_name") or "").lower() == surname
        opposite = sex and f.get("sex") and f.get("sex") != sex
        if married and opposite or (same and opposite):
            dossier.add(model.SPOUSE, name, "vk",
                        url=f"https://vk.com/id{f.get('id')}",
                        confidence=0.55 if married else 0.35,
                        note="муж/жена" if married else "одна фамилия, общие друзья",
                        data={"uid": f.get("id")})
            if not dossier.subject.city and city_name(f):
                dossier.add(model.CITY, city_name(f), "vk", confidence=0.3)
    for f in friends[:15]:
        dossier.add(model.FRIEND, full_name(f) or str(f.get("id")), "vk",
                    url=f"https://vk.com/id{f.get('id')}", confidence=0.4)
    try:
        for g in vk.groups(uid)[:10]:
            dossier.add(model.GROUP, g.get("name", ""), "vk",
                        url=f"https://vk.com/{g.get('screen_name') or 'club' + str(g.get('id'))}",
                        confidence=0.3)
    except (VkError, TransportError):
        pass


def run(dossier, vk, friend_limit=200):
    phone = dossier.subject.phone
    if phone:
        try:
            row = vk.by_phone(phone)
        except Captcha:
            dossier.add(model.ERROR, "VK просит капчу на поиске по номеру", "vk")
            row = None
        except VkError as e:
            dossier.add(model.ERROR, f"VK: {e}", "vk")
            row = None
        if row:
            fact = add_profile(dossier, vk, row)
            if fact:
                add_entourage(dossier, vk, fact, friend_limit)
            return
    if dossier.subject.name:
        try:
            for row in vk.search(dossier.subject.name, count=10):
                add_profile(dossier, vk, row)
        except VkError as e:
            dossier.add(model.ERROR, f"VK поиск: {e}", "vk")
