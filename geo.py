#!/usr/bin/env python3
"""Resolve country/city/ISP/coords for targets.json via ip-api.com batch."""
import json
import sys
import urllib.request

BATCH = "http://ip-api.com/batch?fields=status,country,regionName,city,isp,lat,lon,query"


def main(path="targets.json"):
    with open(path) as f:
        cams = json.load(f)
    known = {c["ip"]: c["geo"] for c in cams if c.get("geo")}
    todo = [c["ip"] for c in cams if c["ip"] not in known]
    for i in range(0, len(todo), 90):
        chunk = todo[i:i + 90]
        req = urllib.request.Request(BATCH, json.dumps(chunk).encode(),
                                     {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            rows = json.load(r)
        for ip, row in zip(chunk, rows):
            if row.get("status") == "success":
                known[ip] = {k: row.get(k) for k in
                             ("country", "regionName", "city", "isp", "lat", "lon")}
    for c in cams:
        if c["ip"] in known:
            c["geo"] = known[c["ip"]]
    with open(path, "w") as f:
        json.dump(cams, f, indent=2, ensure_ascii=False)
    for c in cams:
        g = c.get("geo") or {}
        print(f"{c['ip']:16} {g.get('country', '?'):14} {g.get('regionName', '?'):20} "
              f"{g.get('city', '?'):18} {g.get('isp', '?')}")


if __name__ == "__main__":
    main(*sys.argv[1:])
