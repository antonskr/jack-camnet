#!/usr/bin/env python3
"""CONNECT/HTTP forward proxy for reaching v4-only camera hosts from a
v6-only (or filtered) network.

Bind it on any host that still has IPv4 egress, point camcollect.py and
server.py at it with --proxy. IPv6 ingress is supported on purpose: the
sandbox that collects cameras here has v6 but lost its v4 route.

    python3 tools/proxy.py --port 8899 --bind :: --auth u:p --log proxy.log

No third-party dependencies. The proxy does not buffer bodies, so MJPEG
and RTSP-over-TCP pass through untouched.
"""
import argparse
import base64
import ipaddress
import select
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BUFSIZE = 65536
HOP = {"connection", "proxy-connection", "keep-alive", "proxy-authenticate",
       "proxy-authorization", "te", "trailers", "transfer-encoding", "upgrade"}
STATS = {"connect": 0, "http": 0, "denied": 0, "failed": 0, "bytes": 0}
AUTH = ""
ALLOW = []
LOG = None
lock = threading.Lock()


def log(line):
    if not LOG:
        return
    with lock:
        LOG.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {line}\n")
        LOG.flush()


def allowed(ip):
    if not ALLOW:
        return True
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(addr in net for net in ALLOW)


def pump(src, dst, counter=True):
    try:
        while True:
            chunk = src.recv(BUFSIZE)
            if not chunk:
                break
            dst.sendall(chunk)
            if counter:
                with lock:
                    STATS["bytes"] += len(chunk)
    except OSError:
        pass
    finally:
        try:
            dst.shutdown(socket.SHUT_WR)
        except OSError:
            pass


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def deny(self, why):
        with lock:
            STATS["denied"] += 1
        self.send_response(407 if why == "auth" else 403)
        if why == "auth":
            self.send_header("Proxy-Authenticate", 'Basic realm="proxy"')
        self.send_header("Content-Length", "0")
        self.send_header("Connection", "close")
        self.end_headers()
        log(f"deny {why} {self.command} {self.path}")

    def check(self):
        if not AUTH:
            return True
        got = self.headers.get("Proxy-Authorization", "")
        if got.startswith("Basic ") and got[6:].strip() == AUTH:
            return True
        self.deny("auth")
        return False

    def do_CONNECT(self):
        if not self.check():
            return
        host, _, port = self.path.rpartition(":")
        port = int(port or 443)
        if not allowed(host):
            return self.deny("net")
        try:
            upstream = socket.create_connection((host, port), 15)
        except OSError as exc:
            with lock:
                STATS["failed"] += 1
            log(f"fail CONNECT {self.path} {type(exc).__name__}")
            self.close_connection = True
            self.send_response(502)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        with lock:
            STATS["connect"] += 1
        log(f"CONNECT {self.path} {host}")
        self.send_response(200, "Connection established")
        self.end_headers()
        upstream.settimeout(None)
        self.connection.settimeout(None)
        t = threading.Thread(target=pump, args=(upstream, self.connection), daemon=True)
        t.start()
        pump(self.connection, upstream)
        t.join(30)
        upstream.close()
        self.close_connection = True

    def forward(self):
        if not self.check():
            return
        port = 80
        where = self.path.split("//", 1)[-1].split("/", 1)[0]
        if ":" in where:
            host, _, port = where.rpartition(":")
            port = int(port)
        else:
            host = where
        if not allowed(host):
            return self.deny("net")
        lines = [f"{self.command} {self.path} HTTP/1.1"]
        for key, value in self.headers.items():
            if key.lower() in HOP:
                continue
            lines.append(f"{key}: {value}")
        lines.append("Connection: close")
        head = ("\r\n".join(lines) + "\r\n\r\n").encode("latin-1")
        body = b""
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            body = self.rfile.read(length)
        try:
            upstream = socket.create_connection((host, port), 15)
        except OSError as exc:
            with lock:
                STATS["failed"] += 1
            log(f"fail {self.command} {self.path} {type(exc).__name__}")
            self.send_response(502)
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            return
        with lock:
            STATS["http"] += 1
        log(f"{self.command} {self.path}")
        upstream.sendall(head + body)
        self.close_connection = True
        self.wfile.flush()
        self.connection.settimeout(None)
        pump(upstream, self.connection)
        upstream.close()

    def do_GET(self):
        if self.path in ("/", "/health"):
            body = b"proxy ok\n"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.forward()

    do_POST = do_PUT = do_DELETE = do_HEAD = do_OPTIONS = forward

    def do_STATS(self):
        body = (f"{STATS}\n").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def server_bind(self):
        if self.address_family == socket.AF_INET6:
            try:
                self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
            except OSError:
                pass
        super().server_bind()


def parse_auth(spec):
    if not spec:
        return ""
    user, _, pw = spec.partition(":")
    return base64.b64encode(f"{user}:{pw}".encode()).decode()


def bind(port, host):
    for family, kind, addr in ((socket.AF_INET6, Server, (host, port)),
                               (socket.AF_INET, Server, (host, port))):
        Server.address_family = family
        try:
            return Server(addr, Handler)
        except OSError as exc:
            if ":" in host and family == socket.AF_INET6:
                raise
            last = exc
    raise last


def main(argv=None):
    global AUTH, ALLOW, LOG
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8899)
    p.add_argument("--bind", default="::")
    p.add_argument("--auth", default="")
    p.add_argument("--allow", action="append", default=[],
                   help="CIDR that may use the proxy, repeatable")
    p.add_argument("--log", default="")
    a = p.parse_args(argv)
    AUTH = parse_auth(a.auth)
    ALLOW = [ipaddress.ip_network(c) for c in a.allow]
    if a.log:
        LOG = open(a.log, "a", buffering=1)
    srv = bind(a.port, a.bind)
    log(f"listen {a.bind}:{a.port} auth={'yes' if AUTH else 'no'} allow={a.allow}")
    print(f"proxy on {a.bind}:{a.port}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        log(f"stop {STATS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
