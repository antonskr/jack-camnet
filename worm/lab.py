#!/usr/bin/env python3
"""Telnet victims for the worm lab.

Each victim is a login prompt in front of a real /bin/sh on a pty, with its
own home directory and one working default password. That is enough for the
worm to log in, probe python, upload the artifact and start it for real.

    python3 -m worm.lab --count 4 --base-port 2300
"""
import argparse
import os
import pty
import select
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time

ACCOUNTS = [
    ("root", "root"), ("admin", "admin"), ("root", "xc3511"),
    ("admin", "12345"), ("admin", "888888"), ("root", "vizxv"),
]
BANNER = "Linux 5.15.0-lab (busybox) #1 SMP armv7l\n\n{host} login: "


class Victim:
    def __init__(self, port, user, password, root):
        self.port = port
        self.user = user
        self.password = password
        self.root = root
        self.sock = None
        self.stop = threading.Event()
        self.conns = set()
        self.lock = threading.Lock()
        os.makedirs(root, exist_ok=True)

    def start(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", self.port))
        self.sock.listen(8)
        self.sock.settimeout(0.4)
        threading.Thread(target=self.accept, daemon=True).start()
        return self

    def accept(self):
        while not self.stop.is_set():
            try:
                conn, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            with self.lock:
                self.conns.add(conn)
            threading.Thread(target=self.handle, args=(conn,), daemon=True).start()

    def handle(self, conn):
        try:
            conn.settimeout(30)
            conn.sendall(BANNER.format(host=f"lab-{self.port}").encode())
            for _ in range(3):
                user = self.readline(conn, "login: ")
                if user is None:
                    return
                conn.sendall(b"Password: ")
                password = self.readline(conn, "", echo=False)
                if password is None:
                    return
                if user == self.user and password == self.password:
                    conn.sendall(b"\r\nWelcome to lab-%d\r\n" % self.port)
                    self.session(conn)
                    return
                conn.sendall(b"\r\nLogin incorrect\r\nlab-%d login: " % self.port)
        except OSError:
            pass
        finally:
            with self.lock:
                self.conns.discard(conn)
            try:
                conn.close()
            except OSError:
                pass

    def readline(self, conn, prompt, echo=True):
        conn.sendall(prompt.encode()) if prompt else None
        buf = bytearray()
        while b"\n" not in buf:
            try:
                chunk = conn.recv(1)
            except (socket.timeout, OSError):
                return None
            if not chunk:
                return None
            if chunk in (b"\xff",):
                continue
            if chunk in (b"\r", b"\n"):
                if buf:
                    break
                continue
            buf += chunk
            if echo:
                conn.sendall(chunk)
        conn.sendall(b"\r\n")
        return buf.decode("utf-8", "replace").strip()

    def session(self, conn):
        master, slave = pty.openpty()
        env = {
            "PATH": "/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin",
            "HOME": self.root, "USER": self.user, "LOGNAME": self.user,
            "SHELL": "/bin/sh", "TERM": "dumb",
            "PS1": f"lab-{self.port}$ ",
        }
        proc = subprocess.Popen(["/bin/sh"], stdin=slave, stdout=slave,
                                stderr=slave, cwd=self.root, env=env,
                                preexec_fn=os.setsid, close_fds=True)
        os.close(slave)
        conn.sendall(b"\r\n")
        try:
            while not self.stop.is_set():
                ready, _, _ = select.select([conn, master], [], [], 1.0)
                if conn in ready:
                    data = conn.recv(8192)
                    if not data:
                        break
                    os.write(master, data)
                if master in ready:
                    try:
                        data = os.read(master, 8192)
                    except OSError:
                        break
                    if not data:
                        break
                    conn.sendall(data)
        except OSError:
            pass
        finally:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass
            os.close(master)
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                pass

    def close(self):
        self.stop.set()
        try:
            self.sock.close()
        except OSError:
            pass
        with self.lock:
            for conn in list(self.conns):
                try:
                    conn.close()
                except OSError:
                    pass


class Lab:
    def __init__(self, count=4, base_port=2300, root=".cache/worm_lab"):
        self.root = os.path.abspath(root)
        self.victims = []
        for index in range(count):
            user, password = ACCOUNTS[index % len(ACCOUNTS)]
            self.victims.append(Victim(base_port + index, user, password,
                                       os.path.join(self.root, str(base_port + index))))

    def start(self):
        for victim in self.victims:
            victim.start()
        return self

    def hosts(self):
        return [f"127.0.0.1:{v.port}" for v in self.victims]

    def passwords(self):
        return [(v.port, v.user, v.password) for v in self.victims]

    def close(self):
        for victim in self.victims:
            victim.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description="telnet victims for the worm")
    parser.add_argument("--count", type=int, default=4)
    parser.add_argument("--base-port", type=int, default=2300)
    parser.add_argument("--root", default=".cache/worm_lab")
    parser.add_argument("--keep", action="store_true", help="keep home dirs")
    args = parser.parse_args(argv)
    if not shutil.which("python3"):
        print("python3 missing", file=sys.stderr)
        return 1
    lab = Lab(args.count, args.base_port, args.root).start()
    print(f"{len(lab.victims)} victims on 127.0.0.1:{args.base_port}+")
    for port, user, password in lab.passwords():
        print(f"  {port}  {user}:{password or '(empty)'}")
    print("Ctrl-C stops")
    try:
        while True:
            time.sleep(2)
    except KeyboardInterrupt:
        lab.close()
        if not args.keep:
            shutil.rmtree(lab.root, ignore_errors=True)
        return 0


if __name__ == "__main__":
    sys.exit(main())
