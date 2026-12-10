"""Yandex reverse image search (CBIR) by public URL.

Yandex renders matches with JavaScript, and every relay that reaches it
either drops POST bodies or returns the bare shell. So the flow is:
publish the file, build the CBIR link, try to scrape it, and when the
relay returns nothing - leave the ready link in the dossier so the
operator opens it in a browser where JS works.
"""
import html
import json
import re
import urllib.parse

from .. import hosts, model

CBIR = "https://yandex.com/images/search?rpt=imageview&url="
UPLOAD = "https://yandex.ru/images/search"
BLOCK = '{"blocks":[{"block":"b-page_type_search-by-image__link"}]}'
CBIR_ID = re.compile(r"cbir_id=([0-9a-f]{8,})")
DATA_BEM = re.compile(r'data-bem=(["\'])(.+?)\1', re.S)
HREF = re.compile(r'"(?:origUrl|url)":"(https?://[^"]+)"')


def parse_cbir_id(body):
    if isinstance(body, bytes):
        body = body.decode("utf-8", "replace")
    m = CBIR_ID.search(body)
    return m.group(1) if m else ""


def parse_serp(body):
    """Pull result links out of a Yandex serp page or block JSON."""
    if isinstance(body, bytes):
        body = body.decode("utf-8", "replace")
    out, seen = [], set()

    def push(url, title=""):
        url = url.replace("\\/", "/")
        parts = urllib.parse.urlsplit(url)
        host = parts.netloc
        if url in seen or "yandex" in host or "yastatic" in host:
            return
        if parts.path.endswith((".css", ".js", ".svg", ".woff", ".woff2")):
            return
        seen.add(url)
        out.append((url, html.unescape(title), host.lstrip("www.")))

    for _, raw in DATA_BEM.findall(body):
        try:
            data = json.loads(html.unescape(raw))
        except ValueError:
            continue
        stack = [data]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                url = node.get("origUrl") or node.get("url")
                if isinstance(url, str) and url.startswith("http"):
                    push(url, node.get("title", ""))
                stack.extend(node.values())
            elif isinstance(node, list):
                stack.extend(node)
    for url in HREF.findall(body):
        push(url)
    return out


def public_url(transport, photo):
    """Photo is either an existing file or an already public link."""
    if photo.startswith("http"):
        return photo
    return hosts.upload(transport, photo)


def search(transport, photo):
    """Scrape CBIR matches. Returns (matches, public_url, error)."""
    try:
        url = public_url(transport, photo)
    except (RuntimeError, OSError) as e:
        return [], "", str(e)
    link = CBIR + urllib.parse.quote(url, safe="")
    try:
        page = transport.fetch(link, via="translate")
    except Exception as e:
        return [], url, f"{type(e).__name__}: {e}"
    return parse_serp(page.body), url, ""


def run(dossier, transport, friend_limit=0):
    photo = dossier.subject.photo
    if not photo:
        return
    matches, url, error = search(transport, photo)
    for target, title, host in matches[:25]:
        dossier.add(model.PHOTO_MATCH, target, "yandex", url=target,
                    confidence=0.7 if "vk.com" in host else 0.5,
                    note=title, data={"host": host})
    if url:
        link = CBIR + urllib.parse.quote(url, safe="")
        dossier.add(model.NOTE, link, "yandex", url=link, confidence=0.9,
                    note="открыть в браузере: результаты грузятся скриптом")
    if error:
        dossier.add(model.ERROR, f"поиск по фото: {error}", "yandex")
    elif not matches:
        dossier.add(model.MISS, "релей не отдал совпадения, нужен браузер", "yandex")
