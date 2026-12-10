#!/usr/bin/env python3
"""Разведка по списку хостов: отпечаток ПО и открытые артефакты.

Только GET, без записи и брутфорса. DNS решается через DoH: системный
резолвер песочницы отдаёт не все зоны. Сертификаты не проверяются
намеренно — у половины целей они просрочены, для рекона это не важно.

    python3 tools/web_recon.py --targets targets.txt --out .cache/recon
"""
import argparse
import base64
import json
import os
import re
import socket
import ssl
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
MAX_BODY = 300_000
TIMEOUT = 8

# (путь, тип проверки, заметка)
CHECKS = [
    ("/", "home", "главная"),
    ("/robots.txt", "text", "robots"),
    ("/sitemap.xml", "xml", "sitemap"),
    ("/.git/HEAD", "git", "открытый git"),
    ("/.git/config", "gitconfig", "git config"),
    ("/.env", "env", "env-файл"),
    ("/.svn/entries", "svn", "svn"),
    ("/.DS_Store", "dsstore", "DS_Store"),
    ("/bitrix/", "html", "Bitrix"),
    ("/bitrix/admin/", "html", "Bitrix admin"),
    ("/bitrix/.settings.php", "php", "Bitrix settings"),
    ("/restore.php", "html", "Bitrix restore"),
    ("/wp-login.php", "html", "WordPress"),
    ("/wp-json/wp/v2/users", "json", "WP users"),
    ("/administrator/", "html", "Joomla admin"),
    ("/server-status", "html", "Apache status"),
    ("/phpinfo.php", "php", "phpinfo"),
    ("/info.php", "php", "phpinfo"),
    ("/swagger-ui/", "html", "Swagger"),
    ("/openapi.json", "json", "OpenAPI"),
    ("/api/docs", "html", "API docs"),
    ("/graphql", "graphql", "GraphQL"),
    ("/.well-known/security.txt", "text", "security.txt"),
    ("/backup.zip", "zip", "backup.zip"),
    ("/backup.sql", "sql", "backup.sql"),
    ("/dump.sql", "sql", "dump.sql"),
    ("/www.zip", "zip", "www.zip"),
    ("/site.tar.gz", "gzip", "site.tar.gz"),
    ("/admin/", "html", "admin"),
    ("/login/", "html", "login"),
    ("/README.md", "text", "README"),
    ("/__probe_404__", "any", "soft-404"),
]

_dns_cache = {}


def resolve(host):
    if host in _dns_cache:
        return _dns_cache[host]
    ips = []
    try:
        url = f"https://dns.google/resolve?name={urllib.parse.quote(host)}&type=A"
        with urllib.request.urlopen(url, timeout=6) as r:
            data = json.load(r)
        ips = [a["data"] for a in data.get("Answer", []) if a.get("type") == 1]
    except Exception:
        pass
    _dns_cache[host] = ips
    return ips


def http_get(ip, host, path, port=443, tls_min=None):
    """Один GET по HTTPS с SNI на host, но подключением по ip."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    if tls_min is not None:
        ctx.minimum_version = tls_min
    req = (
        f"GET {path} HTTP/1.1\r\nHost: {host}\r\nUser-Agent: {UA}\r\n"
        "Accept: text/html,application/json,*/*\r\n"
        "Accept-Language: ru-RU,ru;q=0.9,en;q=0.8\r\nConnection: close\r\n\r\n"
    ).encode()
    sock = socket.create_connection((ip, port), timeout=TIMEOUT)
    try:
        try:
            s = ctx.wrap_socket(sock, server_hostname=host)
        except ssl.SSLError:
            if tls_min is not None:
                raise
            sock.close()
            return http_get(ip, host, path, port, ssl.TLSVersion.TLSv1)
        s.sendall(req)
        chunks, total = [], 0
        while total < MAX_BODY:
            buf = s.recv(65536)
            if not buf:
                break
            chunks.append(buf)
            total += len(buf)
        raw = b"".join(chunks)
    finally:
        sock.close()
    head, _, body = raw.partition(b"\r\n\r\n")
    lines = head.decode("latin-1").split("\r\n")
    m = re.match(r"HTTP/\d\.\d (\d{3})", lines[0] if lines else "")
    if not m:
        raise ValueError("no status line")
    status = int(m.group(1))
    headers = {}
    for line in lines[1:]:
        k, _, v = line.partition(":")
        headers.setdefault(k.strip().lower(), []).append(v.strip())
    return status, headers, body


def same_site(a, b):
    return a == b or a == "www." + b or b == "www." + a


def fetch(host, path, hop=0):
    ips = resolve(host)
    if not ips:
        return host, 0, {}, b""
    status, headers, body = http_get(ips[0], host, path)
    loc = headers.get("location", [""])[0]
    if status in (301, 302, 303, 307, 308) and loc and hop < 3:
        nxt = urllib.parse.urlparse(urllib.parse.urljoin(f"https://{host}", loc))
        if nxt.hostname and same_site(host, nxt.hostname):
            if nxt.hostname == host and nxt.path in ("", path):
                return host, status, headers, body
            q = ("?" + nxt.query) if nxt.query else ""
            return fetch(nxt.hostname, nxt.path or "/", hop + 1)
    return host, status, headers, body


def text(body, limit=4000):
    return body[:limit].decode("utf-8", "replace")


def looks_html(body):
    head = body[:400].lstrip().lower()
    return head.startswith(b"<!doctype") or head.startswith(b"<html") or b"<head" in head


def valid(kind, status, headers, body):
    if status >= 500:
        return False
    if kind in ("home", "any"):
        return True
    if status in (401, 403):
        return True
    if status != 200:
        return False
    ctype = headers.get("content-type", [""])[0].lower()
    if kind == "git":
        return body.startswith(b"ref:") or re.fullmatch(rb"[0-9a-f]{40}\n", body[:41] or b"")
    if kind == "gitconfig":
        return b"[core]" in body[:2000]
    if kind == "env":
        return b"=" in body[:4000] and not looks_html(body)
    if kind == "svn":
        return body[:2] == b"12" or b"dir" in body[:200]
    if kind == "dsstore":
        return body[:4] == b"\x00\x00\x00\x01" or body[:4] == b"Bud1"
    if kind == "php":
        return b"<?php" in body[:2000] or "php" in ctype
    if kind == "json":
        try:
            json.loads(body[:MAX_BODY])
            return True
        except Exception:
            return False
    if kind == "graphql":
        try:
            return bool(json.loads(body[:5000]).get("data") or json.loads(body[:5000]).get("errors"))
        except Exception:
            return False
    if kind == "xml":
        return body.lstrip()[:1] == b"<"
    if kind == "zip":
        return body[:4] == b"PK\x03\x04"
    if kind == "gzip":
        return body[:2] == b"\x1f\x8b"
    if kind == "sql":
        sample = body[:20000].lower()
        return b"-- mysql" in sample or b"create table" in sample or b"insert into" in sample
    if kind in ("text",):
        return not looks_html(body) and len(body) < 200_000
    if kind == "html":
        return looks_html(body) or status in (401, 403)
    return True


GEN = [
    (re.compile(r'<meta[^>]+name=["\']generator["\'][^>]+content=["\']([^"\']+)', re.I), "meta generator"),
    (re.compile(r'bitrix/(?:js|admin|templates)', re.I), "bitrix paths"),
    (re.compile(r'/wp-(?:content|includes)/', re.I), "wp paths"),
    (re.compile(r'com_content|option=com_', re.I), "joomla paths"),
    (re.compile(r'Powered by ([A-Za-z0-9 ._-]{3,40})', re.I), "powered by"),
    (re.compile(r'(?:laravel|django|rails|phoenix)', re.I), "framework word"),
]


def scan(host):
    res = {"host": host, "ip": (resolve(host) or [""])[0], "findings": [], "fingerprint": []}
    if not res["ip"]:
        res["error"] = "no-dns"
        return res
    try:
        canon, status, headers, body = fetch(host, "/")
    except Exception as e:
        res["error"] = f"{type(e).__name__}: {e}"
        return res
    res["canonical"] = canon
    home = text(body, 200_000)
    res["home_status"] = status
    for h in ("server", "x-powered-by", "x-generator", "via", "x-frame-options",
              "content-security-policy", "strict-transport-security", "x-content-type-options"):
        if h in headers:
            res.setdefault("headers", {})[h] = headers[h]
    if headers.get("set-cookie"):
        res["cookies"] = [c.split(";")[0] for c in headers["set-cookie"]][:10]
    for rx, note in GEN:
        m = rx.search(home)
        if m:
            res["fingerprint"].append(f"{note}: {m.group(1) if m.groups() else 'да'}")

    soft404 = False
    for path, kind, note in CHECKS:
        if path == "/":
            continue
        try:
            _, st, hd, bd = fetch(canon, path)
            if not valid(kind, st, hd, bd):
                continue
        except Exception:
            continue
        if kind in ("home", "any"):
            if path == "/__probe_404__" and st == 200 and len(bd) > 2000 and looks_html(bd):
                soft404 = True
            continue
        if soft404 and kind == "html":
            # при soft-404 отдаём 200 на всё: оставляем только явные маркеры
            sample = text(bd, 20_000).lower()
            if not any(k in sample for k in ("bitrix", "wordpress", "joomla", "swagger", "admin")):
                continue
        res["findings"].append({
            "path": path, "status": st, "note": note,
            "ctype": hd.get("content-type", [""])[0][:80],
            "size": len(bd),
            "sample": text(bd, 300).strip()[:300],
        })
        time.sleep(0.05)
    res["soft404"] = soft404
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--targets", required=True, help="файл со списком хостов")
    ap.add_argument("--out", default=".cache/recon")
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()

    hosts = [l.strip() for l in open(args.targets) if l.strip() and not l.startswith("#")]
    os.makedirs(args.out, exist_ok=True)
    print(f"целей: {len(hosts)}")

    with ThreadPoolExecutor(args.workers) as ex:
        for r in ex.map(scan, hosts):
            with open(os.path.join(args.out, r["host"] + ".json"), "w") as f:
                json.dump(r, f, ensure_ascii=False, indent=1)
            mark = "!" if r.get("findings") else "."
            head = ", ".join(r.get("fingerprint", [])[:2]) or r.get("error", "")
            paths = " ".join(f["path"] for f in r.get("findings", []))
            print(f"{mark} {r['host']} {r.get('home_status', '')} {head} {paths}", flush=True)

    print(f"\nсырые отчёты: {args.out}")


if __name__ == "__main__":
    main()
