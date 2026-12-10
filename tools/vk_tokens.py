#!/usr/bin/env python3
"""Harvest leaked VK tokens from public code and keep the working ones.

  python3 tools/vk_tokens.py                    # проверить 15 кандидатов
  python3 tools/vk_tokens.py --need phone -n 30 # искать именно со scope phone
  python3 tools/vk_tokens.py --out tokens.txt   # сохранить живые

Tokens are public: they live in gists and repositories until the owner
revokes them. Probe is one request per token, so the run is slow on
purpose - VK counts calls per second.
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dossier import tokens  # noqa: E402
from dossier.net import Transport  # noqa: E402


def main():
    p = argparse.ArgumentParser()
    p.add_argument("-n", "--limit", type=int, default=15)
    p.add_argument("--need", default="", help="требуемые scope через запятую")
    p.add_argument("--out", help="файл для живых токенов")
    p.add_argument("--net", default="auto", choices=("auto", "translate"))
    a = p.parse_args()

    transport = Transport(mode=a.net, timeout=25, retries=1)
    need = tuple(s for s in a.need.split(",") if s)
    found = tokens.harvest(transport, limit=a.limit * 4)
    print(f"кандидатов: {len(found)}", flush=True)

    alive = []
    for n, (token, origin) in enumerate(found[:a.limit], 1):
        row = tokens.probe(transport, token)
        mark = "жив" if row["alive"] else "мёртв"
        scopes = ",".join(row["scopes"]) or "-"
        print(f"[{n}/{a.limit}] {mark:5} scopes:{scopes:14} {origin[:40]}"
              f" {token[:18]}…", flush=True)
        if row["alive"]:
            alive.append((token, row))
        time.sleep(0.4)

    good = [(t, r) for t, r in alive if all(s in r["scopes"] for s in need)]
    print(f"\nживых: {len(alive)}, с нужными правами: {len(good)}")
    for token, row in good or alive:
        print(token, ",".join(row["scopes"]) or "-")
    if a.out:
        with open(a.out, "w") as f:
            f.write("\n".join(t for t, _ in (good or alive)))
        print("сохранено:", a.out)
    return 0 if alive else 1


if __name__ == "__main__":
    sys.exit(main())
