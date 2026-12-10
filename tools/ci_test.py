#!/usr/bin/env python3
"""CI smoke: can the runner reach the camera hosts at all."""
import socket
import sys
import time

TARGETS = [("5.149.155.88", 8082), ("5.149.155.88", 23),
           ("62.141.70.118", 80), ("89.222.252.228", 8090),
           ("194.186.159.41", 522)]
ok = 0
for ip, port in TARGETS:
    sock = socket.socket()
    sock.settimeout(5)
    start = time.time()
    try:
        sock.connect((ip, port))
        try:
            sock.settimeout(2)
            banner = sock.recv(80)
        except OSError:
            banner = b""
        ok += 1
        print(f"open {ip}:{port} {time.time() - start:.2f}s {banner[:40]!r}", flush=True)
    except OSError as exc:
        print(f"fail {ip}:{port} {type(exc).__name__} {time.time() - start:.2f}s", flush=True)
    finally:
        sock.close()
print(f"{ok}/{len(TARGETS)} reachable")
sys.exit(0 if ok else 1)
