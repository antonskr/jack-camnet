#!/usr/bin/env python3
"""Pull free proxy lists and keep only the ones that actually tunnel.

  python3 tools/proxy_scan.py                       # RU lists, ports 80/443
  python3 tools/proxy_scan.py --ports 80,443,8080 --target https://api.vk.com

Free proxies die in hours, so this is a cron job, not a one-off: run it
before a batch and wire the result into --net proxy.
"""
import argparse
import json
import re
import socket
import ssl
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

LIST_SOURCES = [
    "https://api.proxyscrape.com/v2/?request=displayproxies&protocol=http&timeout=5000&country=RU&ssl=all&anonymity=all",
    "https://api.proxyscrape.com/v2/?request=displayproxies&protocol=socks5&timeout=5000&country=RU&ssl=all&anonymity=all",
    "https://raw.githubusercontent.com/hookzof/socks5_list/master/proxy.txt",
    "https://proxylist.geonode.com/api/proxy-list?limit=100&page={page}&sort_by=lastChecked&sort_type=desc&country=RU",
]
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126 Safari/537.36")
PATTERN = re.compile(r"\b(\d{1,3}(?:\.\d{1,3}){3}):(\d{2,5})\b")


def fetch(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def collect(ports, pages=2):
    found, seen = [], set()
    for src in LIST_SOURCES:
        urls = ([src.format(page=p) for p in range(1, pages + 1)]
                if "{page}" in src else [src])
        for url in urls:
            try:
                raw = fetch(url)
            except Exception as e:
                print(f"skip {url.split('?')[0]}: {type(e).__name__}", file=sys.stderr)
                continue
            if url.endswith("json") or "geonode" in url:
                try:
                    raw = "\n".join(f'{r["ip"]}:{r["port"]}'
                                    for r in json.loads(raw)["data"])
                except Exception:
                    pass
            for host, port in PATTERN.findall(raw):
                if int(port) not in ports:
                    continue
                item = f"{host}:{port}"
                if item not in seen:
                    seen.add(item)
                    found.append(item)
    return found


def probe(proxy, target, timeout):
    host, port = proxy.rsplit(":", 1)
    try:
        with socket.create_connection((host, int(port)), timeout) as s:
            s.sendall((f"CONNECT {target}:443 HTTP/1.1\r\nHost: {target}:443\r\n\r\n")
                      .encode())
            head = s.recv(64)
            if b" 200" not in head:
                return None
            s.settimeout(timeout)
            with ssl.create_default_context().wrap_socket(s, server_hostname=target):
                pass
        return proxy
    except (OSError, ssl.SSLError):
        return None


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--ports", default="80,443")
    p.add_argument("--target", default="api.vk.com")
    p.add_argument("--timeout", type=float, default=6.0)
    p.add_argument("--workers", type=int, default=60)
    p.add_argument("--out", default="proxies.txt")
    a = p.parse_args()
    ports = {int(x) for x in a.ports.split(",")}
    candidates = collect(ports)
    print(f"кандидатов на портах {sorted(ports)}: {len(candidates)}")
    with ThreadPoolExecutor(a.workers) as pool:
        alive = [r for r in pool.map(lambda c: probe(c, a.target, a.timeout),
                                     candidates) if r]
    with open(a.out, "w") as f:
        f.write("\n".join(alive))
    print(f"живых: {len(alive)} -> {a.out}")
    for item in alive:
        print("  http://" + item)


if __name__ == "__main__":
    main()
