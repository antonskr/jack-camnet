#!/usr/bin/env python3
"""Local web UI for findperson: form, live run log, rendered dossier.

  python3 webapp.py            # http://127.0.0.1:8770

Same engine as the CLI (`dossier/runner.py`), no build step, no CDN.
Binds to loopback only: the VK token sits in the page.
"""
import argparse
import json
import os
import socket
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from dossier import runner, score
from dossier.sources import ORDER, SOURCES

ROOT = os.path.dirname(os.path.abspath(__file__))
INDEX = os.path.join(ROOT, "web", "dossier.html")
STORE = os.path.join(ROOT, ".cache", "runs")
RUNS = {}
MAX_BODY = 12 * 1024 * 1024


def free_port(start=8770, tries=40):
    for port in range(start, start + tries):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise SystemExit("нет свободного порта")


def meta():
    from dossier.sources import telegram
    return {
        "sources": [{"name": n, "title": SOURCES[n][0],
                     "needs": ("vk-token" if n == "vk" else
                               "telegram-session" if n == "telegram" else
                               "photo" if n == "yandex" else
                               "phone" if n == "phone" else "")}
                    for n in ORDER],
        "modes": list(runner.NET_MODES),
        "telethon": telegram.available(),
        "env_token": bool(os.environ.get("VK_TOKEN")),
        "env_telegram": all(os.environ.get(k) for k in
                            ("TG_SESSION", "TG_API_ID", "TG_API_HASH")),
        "default_sources": ["phone", "yandex", "vk"],
    }


def history():
    rows = []
    if os.path.isdir(STORE):
        for name in sorted(os.listdir(STORE), reverse=True)[:40]:
            if not name.endswith(".json"):
                continue
            try:
                with open(os.path.join(STORE, name), encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError):
                continue
            rows.append({"id": data.get("id"), "created": data.get("created"),
                         "status": data.get("status"),
                         "subject": data.get("subject", {}),
                         "counts": data.get("counts", {})})
    return rows


def load_run(run_id):
    run = RUNS.get(run_id)
    if run:
        return run
    path = os.path.join(STORE, run_id + ".json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    run = runner.Run.__new__(runner.Run)
    run.id = run_id
    run.status = data.get("status", "done")
    run.created = data.get("created", 0)
    run.events = []
    run.cond = None
    run.cancelled = data.get("cancelled", False)
    run.config = type("C", (), {"sources": [], "net": "auto"})()
    run.subject = type("S", (), data.get("subject", {}))()
    run.dossier = None
    run._snapshot = data
    return run


def snapshot(run):
    if getattr(run, "_snapshot", None):
        return run._snapshot
    return run.snapshot()


class Handler(BaseHTTPRequestHandler):
    server_version = "dossier/0.2"

    def log_message(self, fmt, *args):
        if "/api/events/" not in self.path:
            sys.stderr.write("%s %s\n" % (self.command, self.path))

    def send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False, default=str).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path, ctype="text/html; charset=utf-8"):
        try:
            with open(path, "rb") as f:
                body = f.read()
        except OSError:
            return self.send_json({"error": "файл не найден"}, 404)
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            raise runner.ConfigError("слишком большой запрос")
        raw = self.rfile.read(length) if length else b"{}"
        return json.loads(raw or b"{}")

    # ---- routes -----------------------------------------------------
    def do_GET(self):
        url = urlparse(self.path)
        path = url.path
        if path in ("/", "/index.html"):
            return self.send_file(INDEX)
        if path == "/favicon.ico":
            self.send_response(204)
            return self.end_headers()
        if path == "/api/meta":
            return self.send_json(meta())
        if path == "/api/runs":
            return self.send_json({"runs": history()})
        if path.startswith("/api/events/"):
            return self.events(path.rsplit("/", 1)[-1])
        if path.startswith("/api/run/"):
            run = load_run(path.rsplit("/", 1)[-1])
            if not run:
                return self.send_json({"error": "прогон не найден"}, 404)
            return self.send_json(snapshot(run))
        if path.startswith("/export/"):
            name = path.rsplit("/", 1)[-1]
            run_id, _, ext = name.partition(".")
            run = load_run(run_id)
            if not run:
                return self.send_json({"error": "прогон не найден"}, 404)
            if ext == "json":
                return self.send_file(os.path.join(STORE, run_id + ".json"),
                                      "application/json; charset=utf-8")
            body = (run.html() if run.dossier else
                    json.dumps(snapshot(run), ensure_ascii=False)).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Disposition",
                             f'attachment; filename="dossier-{run_id}.html"')
            self.send_header("Content-Length", str(len(body)))
            return self.end_headers() or self.wfile.write(body)
        return self.send_json({"error": "нет такого маршрута"}, 404)

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            if path == "/api/run":
                payload = self.body()
                config = runner.Config.from_payload(
                    payload, os.path.join(ROOT, ".cache", "uploads"))
                run = runner.Run(config, STORE).start()
                RUNS[run.id] = run
                return self.send_json({"id": run.id})
            if path.startswith("/api/cancel/"):
                run = RUNS.get(path.rsplit("/", 1)[-1])
                if not run:
                    return self.send_json({"error": "прогон не найден"}, 404)
                return self.send_json({"cancelled": run.cancel()})
            if path == "/api/probe":
                return self.send_json(self.probe(self.body()))
        except runner.ConfigError as e:
            return self.send_json({"error": str(e)}, 400)
        except ValueError:
            return self.send_json({"error": "битый JSON"}, 400)
        return self.send_json({"error": "нет такого маршрута"}, 404)

    def do_DELETE(self):
        path = urlparse(self.path).path
        if path.startswith("/api/run/"):
            run_id = path.rsplit("/", 1)[-1]
            RUNS.pop(run_id, None)
            target = os.path.join(STORE, run_id + ".json")
            if os.path.exists(target):
                os.remove(target)
                return self.send_json({"deleted": True})
            return self.send_json({"error": "нет такого"}, 404)
        return self.send_json({"error": "нет такого маршрута"}, 404)

    # ---- streaming --------------------------------------------------
    def events(self, run_id):
        run = RUNS.get(run_id)
        if not run:
            return self.send_json({"error": "прогон не найден"}, 404)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        try:
            for event in run.follow():
                chunk = "data: " + json.dumps(event, ensure_ascii=False,
                                              default=str) + "\n\n"
                self.wfile.write(chunk.encode())
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass

    def probe(self, payload):
        """One quick request through the chosen transport, to test reachability."""
        from dossier.net import Transport, TransportError
        mode = (payload or {}).get("mode") or "auto"
        transport = Transport(mode=mode, proxy=(payload or {}).get("proxy"),
                              timeout=12, cache_dir="", retries=0)
        started = time.time()
        try:
            resp = transport.fetch("https://api.vk.com/method/users.get?v=5.199",
                                   via=None if mode == "auto" else mode)
        except TransportError as e:
            return {"ok": False, "mode": mode, "error": e.reason}
        return {"ok": resp.status < 500, "mode": mode, "via": resp.via,
                "status": resp.status,
                "ms": int((time.time() - started) * 1000)}


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int)
    p.add_argument("--open", action="store_true", help="открыть браузер")
    a = p.parse_args(argv)
    port = a.port or free_port()
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}"
    print(f"досье: {url}  (Ctrl+C — стоп)")
    if a.open:
        import webbrowser
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nостановлено")
    return 0


if __name__ == "__main__":
    sys.exit(main())
