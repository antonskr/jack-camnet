import base64
import http.server
import socket
import threading
import unittest
import urllib.error
import urllib.request
from contextlib import contextmanager

from tools import proxy

BODY = b"hello through proxy"


class Upstream(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(BODY)))
        self.end_headers()
        self.wfile.write(BODY)

    def log_message(self, *a):
        pass


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@contextmanager
def running(handler, port):
    srv = proxy.Server(("127.0.0.1", port), handler)
    threading.Thread(target=srv.serve_forever, args=(0.1,), daemon=True).start()
    try:
        yield srv
    finally:
        srv.shutdown()
        srv.server_close()


class Proxy(unittest.TestCase):
    def setUp(self):
        proxy.Server.address_family = socket.AF_INET
        proxy.AUTH = ""
        proxy.ALLOW = []
        self.up_port = free_port()
        Upstream.address_family = socket.AF_INET
        self.up = http.server.ThreadingHTTPServer(("127.0.0.1", self.up_port), Upstream)
        self.up.daemon_threads = True
        threading.Thread(target=self.up.serve_forever, args=(0.1,), daemon=True).start()
        self.url = f"http://127.0.0.1:{self.up_port}/x"

    def tearDown(self):
        self.up.shutdown()
        self.up.server_close()

    def get(self, port, auth=None):
        req = urllib.request.Request(self.url)
        if auth:
            req.add_header("Proxy-Authorization", "Basic " + auth)
        op = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": f"http://127.0.0.1:{port}"}))
        return op.open(req, timeout=5)

    def test_forwards(self):
        port = free_port()
        with running(proxy.Handler, port):
            with self.get(port) as r:
                self.assertEqual(r.status, 200)
                self.assertEqual(r.read(), BODY)

    def test_auth(self):
        port = free_port()
        proxy.AUTH = base64.b64encode(b"u:p").decode()
        with running(proxy.Handler, port):
            with self.assertRaises(urllib.error.HTTPError) as err:
                self.get(port)
            self.assertEqual(err.exception.code, 407)
            with self.get(port, proxy.AUTH) as r:
                self.assertEqual(r.status, 200)

    def test_allow_list(self):
        import ipaddress
        port = free_port()
        proxy.ALLOW = [ipaddress.ip_network("10.0.0.0/8")]
        with running(proxy.Handler, port):
            with self.assertRaises(urllib.error.HTTPError) as err:
                self.get(port)
            self.assertEqual(err.exception.code, 403)

    def test_connect(self):
        port = free_port()
        with running(proxy.Handler, port):
            s = socket.create_connection(("127.0.0.1", port), 5)
            s.sendall(f"CONNECT 127.0.0.1:{self.up_port} HTTP/1.1\r\nHost: x\r\n\r\n".encode())
            head = s.recv(200)
            self.assertIn(b"200", head)
            s.sendall(f"GET /x HTTP/1.0\r\n\r\n".encode())
            s.shutdown(socket.SHUT_WR)
            data = b""
            while True:
                chunk = s.recv(4096)
                if not chunk:
                    break
                data += chunk
            s.close()
            self.assertIn(BODY, data)


if __name__ == "__main__":
    unittest.main()
