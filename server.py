#!/usr/bin/env python3
"""Local viewer for collected cameras.

Reads cams.db (see camcollect.py), serves a paged grid, cached thumbs, live
MJPEG proxies and a "try credentials" endpoint. No third-party dependencies.

    python3 server.py [--port 8765] [--proxy http://127.0.0.1:8899]
"""
import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

import camstore

ROOT = os.path.dirname(os.path.abspath(__file__))
FFMPEG = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
PORT = 8765
SNAP_TTL = 5.0
THUMB_TTL = 15.0
GRAB = threading.Semaphore(3)
LIVE = threading.Semaphore(2)
RELAY = "https://wsrv.nl/?n=-1&w=800&output=jpg&url="
PROXY = os.environ.get("CAMPROXY", "")
snap_cache = {}
snap_lock = threading.Lock()


def opener():
    if PROXY:
        return urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}))
    return urllib.request.build_opener()


def is_http(cam):
    return cam["kind"] != "rtsp" and str(cam["url"]).startswith("http")


def rtsp_url(cam, with_creds=True):
    auth = ""
    if with_creds and cam["user"]:
        auth = f"{cam['user']}:{cam['pass']}@"
    return f"rtsp://{auth}{cam['host']}:{cam['port']}{cam['path'] or '/'}"


def source(cam):
    return cam["url"] if is_http(cam) else rtsp_url(cam)


def describe(cam, user=None, password=None):
    """Probe the source with optional Basic creds. Returns (code, head)."""
    if is_http(cam):
        req = urllib.request.Request(cam["url"], headers={"User-Agent": "camview"})
        user = cam["user"] if user is None else user
        password = cam["pass"] if password is None else password
        if user:
            token = base64.b64encode(f"{user}:{password}".encode()).decode()
            req.add_header("Authorization", "Basic " + token)
        try:
            with opener().open(req, timeout=8) as r:
                return r.status, ""
        except urllib.error.HTTPError as e:
            return e.code, ""
        except OSError as e:
            return 0, type(e).__name__
    url = rtsp_url(cam, with_creds=False)
    user = cam["user"] if user is None else user
    password = cam["pass"] if password is None else password
    auth = ""
    if user:
        token = base64.b64encode(f"{user}:{password}".encode()).decode()
        auth = f"Authorization: Basic {token}\r\n"
    req = f"DESCRIBE {url} RTSP/1.0\r\nCSeq: 1\r\nAccept: application/sdp\r\n"
    for attempt in (0, 1):
        body = (req + auth + "\r\n").encode()
        try:
            with socket.create_connection((cam["host"], cam["port"]), 5) as s:
                s.settimeout(5)
                s.sendall(body)
                head = s.recv(2048).decode("utf-8", "replace")
        except OSError as e:
            return 0, type(e).__name__
        code = int(re.match(r"RTSP/1\.0 (\d{3})", head).group(1)) if head.startswith("RTSP/") else 0
        if code != 401 or not user or attempt or "digest" not in head.lower():
            return code, head
        m = re.search(r'nonce="([^"]+)"', head)
        r = re.search(r'realm="([^"]+)"', head)
        if not (m and r):
            return code, head
        md5 = lambda v: hashlib.md5(v.encode()).hexdigest()
        ha1, ha2 = md5(f"{user}:{r.group(1)}:{password}"), md5(f"DESCRIBE:{url}")
        resp = md5(f"{ha1}:{m.group(1)}:{ha2}")
        auth = (f'Authorization: Digest username="{user}", realm="{r.group(1)}", '
                f'nonce="{m.group(1)}", uri="{url}", response="{resp}"\r\n')
    return code, head


def grab_frame(cam, timeout=12):
    if is_http(cam):
        for url in (cam["url"], RELAY + quote(cam["url"], safe="")):
            req = urllib.request.Request(url, headers={"User-Agent": "camview"})
            if cam["user"]:
                token = base64.b64encode(f"{cam['user']}:{cam['pass']}".encode()).decode()
                req.add_header("Authorization", "Basic " + token)
            try:
                with opener().open(req, timeout=timeout) as r:
                    buf = b""
                    for _ in range(60):
                        chunk = r.read(8192)
                        if not chunk:
                            break
                        buf += chunk
                        start = buf.find(b"\xff\xd8")
                        if start >= 0:
                            end = buf.find(b"\xff\xd9", start + 2)
                            if end > 0:
                                return buf[start:end + 2]
            except OSError:
                continue
        return None
    if not GRAB.acquire(timeout=timeout):
        return None
    try:
        cmd = [FFMPEG, "-nostdin", "-loglevel", "error", "-rtsp_transport", "tcp",
               "-timeout", "8000000", "-i", rtsp_url(cam), "-frames:v", "1",
               "-vf", "scale=1280:-2", "-q:v", "4", "-f", "mjpeg", "-"]
        out = subprocess.run(cmd, capture_output=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    finally:
        GRAB.release()
    return out if len(out) > 1000 else None


def thumb_file(cam):
    return camstore.thumb_path(cam["id"])


def serve_thumb(cam):
    path = thumb_file(cam)
    stamp = os.path.getmtime(path) if os.path.exists(path) else 0
    if stamp and time.time() - stamp < THUMB_TTL:
        with open(path, "rb") as f:
            return f.read()
    if cam["state"] != "open":
        img = None
    else:
        img = grab_frame(cam, 8)
    if img:
        with open(path, "wb") as f:
            f.write(img)
        return img
    if stamp:
        with open(path, "rb") as f:
            return f.read()
    if cam["shot"] and os.path.exists(os.path.join(ROOT, cam["shot"])):
        with open(os.path.join(ROOT, cam["shot"]), "rb") as f:
            return f.read()
    return None


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def handle_error(self, request, client_address):
        if isinstance(sys.exc_info()[1], (BrokenPipeError, ConnectionResetError)):
            return
        super().handle_error(request, client_address)

    def send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def cam_by_id(self, cid):
        return camstore.get(self.con, cid)

    def do_GET(self):
        self.con = camstore.connect()
        u = urlparse(self.path)
        path, query = u.path, parse_qs(u.query)
        if path == "/":
            with open(os.path.join(ROOT, "web", "index.html"), "rb") as f:
                return self.send(200, f.read(), "text/html; charset=utf-8")
        if path == "/api/cams":
            state = (query.get("state") or [""])[0]
            q = (query.get("q") or [""])[0]
            country = (query.get("country") or ["Russia"])[0]
            if country == "all":
                country = ""
            limit = min(int((query.get("limit") or ["24"])[0]), 60)
            offset = max(int((query.get("offset") or ["0"])[0]), 0)
            rows = camstore.page(self.con, state, q, limit, offset, country)
            out = {"total": camstore.count(self.con, state, q, country),
                   "stats": camstore.stats(self.con),
                   "cams": [{"id": c["id"], "host": c["host"], "port": c["port"],
                             "label": c["label"], "state": c["state"],
                             "url": source(c), "thumb": f"/thumb/{c['id']}",
                             "shot": c["shot"], "kind": c["kind"],
                             "svc": c["svc"], "shell": c["shell"],
                             "stage": c["stage"], "banner": c["svc_banner"],
                             "desc": c["desc"] or c["note"], "city": c["city"],
                             "region": c["region"], "isp": c["isp"],
                             "lat": c["lat"], "lon": c["lon"]} for c in rows]}
            return self.send(200, json.dumps(out, ensure_ascii=False).encode())
        if path == "/api/stats":
            return self.send(200, json.dumps(camstore.stats(self.con)).encode())
        if path.startswith("/thumb/"):
            cam = self.cam_by_id(path[7:])
            img = serve_thumb(cam) if cam else None
            return self.send(200, img, "image/jpeg") if img else \
                self.send(503, b"offline", "text/plain")
        if path.startswith("/snap/"):
            cam = self.cam_by_id(path[6:])
            if not cam:
                return self.send(404, b"{}")
            with snap_lock:
                hit = snap_cache.get(cam["id"])
            if hit and time.time() - hit[0] < SNAP_TTL:
                return self.send(200, hit[1], "image/jpeg")
            img = grab_frame(cam)
            if img:
                with snap_lock:
                    snap_cache[cam["id"]] = (time.time(), img)
                return self.send(200, img, "image/jpeg")
            fp = thumb_file(cam)
            if os.path.exists(fp):
                with open(fp, "rb") as f:
                    return self.send(200, f.read(), "image/jpeg")
            return self.send(503, b"offline", "text/plain")
        if path.startswith("/stream/"):
            cam = self.cam_by_id(path[8:])
            return self.stream_mjpeg(cam) if cam else self.send(404, b"{}")
        if path.startswith("/shots/") or path.startswith("/thumbs/"):
            name = os.path.basename(path)
            fp = os.path.join(camstore.THUMBS, name) if path.startswith("/thumbs/") \
                else os.path.join(ROOT, "shots", name)
            if os.path.exists(fp):
                with open(fp, "rb") as f:
                    return self.send(200, f.read(), "image/jpeg")
            return self.send(404, b"")
        return self.send(404, b"not found", "text/plain")

    def stream_mjpeg(self, cam):
        if is_http(cam):
            return self.stream_http(cam)
        cmd = [FFMPEG, "-nostdin", "-loglevel", "error",
               "-rtsp_transport", "tcp", "-rtsp_flags", "prefer_tcp",
               "-fflags", "nobuffer+discardcorrupt", "-flags", "low_delay",
               "-probesize", "32k", "-analyzeduration", "0",
               "-timeout", "8000000", "-i", rtsp_url(cam),
               "-an", "-vf", "scale=640:-2,fps=6", "-q:v", "10",
               "-f", "mpjpeg", "-"]
        if not LIVE.acquire(timeout=10):
            return self.send(503, b"busy", "text/plain")
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, bufsize=0)
        except OSError:
            LIVE.release()
            return self.send(500, b"ffmpeg", "text/plain")
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.flush()
        buf = b""
        try:
            while True:
                chunk = proc.stdout.read(16384)
                if not chunk:
                    break
                buf += chunk
                while True:
                    a = buf.find(b"\xff\xd8")
                    b = buf.find(b"\xff\xd9", a + 2) if a >= 0 else -1
                    if a < 0 or b < 0:
                        break
                    frame = buf[a:b + 2]
                    buf = buf[b + 2:]
                    self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n"
                                     b"Content-Length: " + str(len(frame)).encode() +
                                     b"\r\n\r\n" + frame + b"\r\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            proc.kill()
            proc.wait()
            LIVE.release()

    def stream_http(self, cam, fps=4):
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.flush()
        try:
            while True:
                frame = grab_frame(cam)
                if not frame:
                    time.sleep(1)
                    continue
                self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n"
                                 b"Content-Length: " + str(len(frame)).encode() +
                                 b"\r\n\r\n" + frame + b"\r\n")
                self.wfile.flush()
                time.sleep(1.0 / fps)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self):
        self.con = camstore.connect()
        u = urlparse(self.path)
        n = int(self.headers.get("Content-Length", 0))
        data = json.loads(self.rfile.read(n) or b"{}")
        if u.path == "/api/try":
            cam = self.cam_by_id(data.get("id"))
            if not cam:
                return self.send(404, b"{}")
            user, password = data.get("user", ""), data.get("pass", "")
            code, head = describe(cam, user, password)
            realm = re.search(r'realm="([^"]*)"', head)
            if code == 200:
                camstore.set_creds(self.con, cam["id"], user, password)
                snap_cache.pop(cam["id"], None)
            return self.send(200, json.dumps(
                {"code": code, "realm": realm.group(1) if realm else ""}).encode())
        return self.send(404, b"{}")


def main():
    global PORT, PROXY
    p = argparse.ArgumentParser()
    p.add_argument("port", nargs="?", type=int, default=PORT)
    p.add_argument("--proxy", default=PROXY)
    a = p.parse_args()
    PORT, PROXY = a.port, a.proxy
    con = camstore.connect()
    camstore.import_seed(con)
    for port in range(PORT, PORT + 30):
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            continue
    else:
        raise SystemExit(f"no free port in {PORT}..{PORT + 30}")
    srv.daemon_threads = True
    print(f"http://localhost:{port}  ({camstore.count(con, '')} camps, "
          f"{camstore.stats(con)})", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    sys.exit(main())
