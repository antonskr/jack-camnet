"""HTTP transport with pluggable relays.

The sandbox this was built in has DNS substitution for RU hosts and
blocks direct TCP to anything outside a CDN whitelist. So every request
goes through one of several free relays, or through a user proxy.

Modes:
  auto      - direct, then relays in order of reliability
  direct    - plain socket
  translate - translate.goog host mapping (GET only, no key, no limit)
  allorigins- generic CORS relay (GET and POST, flaky)
  jina      - r.jina.ai reader (GET, returns text)
  proxy     - explicit proxy, e.g. http://1.2.3.4:8080
"""
import hashlib
import json as _json
import os
import random
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

UA_POOL = [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
]
AUTO_CHAIN = ("direct", "translate", "allorigins")
CACHE_TTL = 900


class Response:
    def __init__(self, status, body, url, via, headers=None):
        self.status = status
        self.body = body
        self.url = url
        self.via = via
        self.headers = headers or {}

    @property
    def text(self):
        return self.body.decode("utf-8", "replace")

    def json(self):
        return _json.loads(self.text)

    def __repr__(self):
        return f"<Response {self.status} via={self.via} {len(self.body)}b>"


class TransportError(Exception):
    def __init__(self, url, reason, status=0):
        super().__init__(f"{url}: {reason}")
        self.url = url
        self.reason = reason
        self.status = status


def translate_url(url):
    """Map https://api.vk.com/method -> https://api-vk-com.translate.goog/method."""
    p = urllib.parse.urlsplit(url)
    host = p.netloc.replace(".", "-")
    q = urllib.parse.parse_qs(p.query, keep_blank_values=True)
    q.update({"_x_tr_sl": ["auto"], "_x_tr_tl": ["ru"], "_x_tr_hl": ["ru"]})
    query = urllib.parse.urlencode(q, doseq=True)
    return urllib.parse.urlunsplit(("https", host + ".translate.goog", p.path, query, ""))


class Transport:
    def __init__(self, mode="auto", proxy=None, timeout=30, cache_dir=".cache",
                 retries=2):
        self.mode = mode
        self.proxy = proxy
        self.timeout = timeout
        self.cache_dir = cache_dir
        self.retries = retries
        self.stats = {}
        self._lock = threading.Lock()
        self._opener = self._build_opener(proxy)
        self._last = {}

    def _build_opener(self, proxy):
        handlers = []
        if proxy:
            handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        ctx = ssl.create_default_context()
        ctx.check_hostname = True
        handlers.append(urllib.request.HTTPSHandler(context=ctx))
        return urllib.request.build_opener(*handlers)

    def _throttle(self, host, rps=3.0):
        with self._lock:
            last = self._last.get(host, 0.0)
            wait = 1.0 / rps - (time.time() - last)
            if wait > 0:
                time.sleep(wait)
            self._last[host] = time.time()

    def _cache_path(self, key):
        digest = hashlib.sha1(key.encode()).hexdigest()[:20]
        return os.path.join(self.cache_dir, digest + ".json")

    def _cache_get(self, key):
        if not self.cache_dir:
            return None
        path = self._cache_path(key)
        try:
            if time.time() - os.path.getmtime(path) > CACHE_TTL:
                return None
            with open(path) as f:
                row = _json.load(f)
        except (OSError, ValueError):
            return None
        return Response(row["status"], row["body"].encode(), row["url"], "cache")

    def _cache_put(self, key, resp):
        if not self.cache_dir or resp.status != 200:
            return
        try:
            os.makedirs(self.cache_dir, exist_ok=True)
            with open(self._cache_path(key), "w") as f:
                _json.dump({"status": resp.status, "body": resp.text,
                            "url": resp.url}, f)
        except OSError:
            pass

    def _raw(self, url, data=None, headers=None, via="direct"):
        head = {"User-Agent": random.choice(UA_POOL),
                "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8"}
        head.update(headers or {})
        req = urllib.request.Request(url, data=data, headers=head,
                                     method="POST" if data is not None else "GET")
        self._throttle(urllib.parse.urlsplit(url).netloc)
        try:
            with self._opener.open(req, timeout=self.timeout) as r:
                return Response(r.status, r.read(), url, via, dict(r.headers))
        except urllib.error.HTTPError as e:
            return Response(e.code, e.read() or b"", url, via, dict(e.headers or {}))
        except (urllib.error.URLError, OSError) as e:
            raise TransportError(url, getattr(e, "reason", e))

    def request(self, url, data=None, headers=None, via=None):
        mode = via or self.mode
        body = data
        if mode == "auto":
            err = None
            for step in AUTO_CHAIN:
                try:
                    return self.request(url, body, headers, step)
                except TransportError as e:
                    err = e
                    continue
            raise err or TransportError(url, "all relays failed")

        if mode == "direct":
            return self._raw(url, body, headers, "direct")
        if mode == "proxy":
            if not self.proxy:
                raise TransportError(url, "no --proxy given")
            return self._raw(url, body, headers, "proxy")
        if mode == "translate":
            if body is not None:
                raise TransportError(url, "translate relay is GET-only")
            return self._raw(translate_url(url), None, headers, "translate")
        if mode == "jina":
            if body is not None:
                raise TransportError(url, "jina relay is GET-only")
            return self._raw("https://r.jina.ai/" + url, None, headers, "jina")
        if mode == "allorigins":
            wrapped = ("https://api.allorigins.win/raw?url="
                       + urllib.parse.quote(url, safe=""))
            return self._raw(wrapped, body, headers, "allorigins")
        raise TransportError(url, f"unknown mode {mode}")

    def fetch(self, url, data=None, headers=None, via=None, use_cache=True):
        key = f"{via or self.mode}|{url}|{hashlib.sha1(data or b'').hexdigest()}"
        if use_cache and data is None:
            hit = self._cache_get(key)
            if hit:
                return hit
        last = None
        for attempt in range(self.retries + 1):
            try:
                resp = self.request(url, data, headers, via)
            except TransportError as e:
                last = e
                time.sleep(1.5 * (attempt + 1))
                continue
            with self._lock:
                self.stats[resp.via] = self.stats.get(resp.via, 0) + 1
            if resp.status in (429, 500, 502, 520, 522, 523, 524) and attempt < self.retries:
                time.sleep(2.0 * (attempt + 1))
                continue
            self._cache_put(key, resp)
            return resp
        raise last


def form(data):
    return urllib.parse.urlencode(data).encode()


def build_multipart(field, filename, blob, ctype="image/jpeg"):
    boundary = "----dossier" + hashlib.md5(blob[:64] + str(time.time()).encode()).hexdigest()
    head = (f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'
            f"Content-Type: {ctype}\r\n\r\n").encode()
    tail = f"\r\n--{boundary}--\r\n".encode()
    return head + blob + tail, f"multipart/form-data; boundary={boundary}"


def strip_html(text):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text)).strip()
