#!/usr/bin/env python3
"""Collect a dossier on a person from open sources: phone, photo, name.

  python3 findperson.py --phone 89161234567 --vk-token ... --out d.html
  python3 findperson.py --photo face.jpg --name "Сергей Волков" --city Москва
  python3 findperson.py --demo
  python3 webapp.py            # то же самое в браузере

Everything is best effort: each source fails on its own without taking
the run down, misses are recorded instead of hidden.
"""
import argparse
import os
import sys

from dossier import demo, phone as phonelib, report, runner, score

LEVELS = {"error": "!", "warn": "~", "info": "."}


def parse_args(argv):
    p = argparse.ArgumentParser(description="OSINT dossier by phone/photo/name")
    p.add_argument("--phone", help="номер, любой формат")
    p.add_argument("--photo", help="файл или публичный URL картинки")
    p.add_argument("--name", help="ФИО для поиска")
    p.add_argument("--city", help="город для сужения поиска")
    p.add_argument("--sources", default="phone,yandex,vk",
                   help="через запятую: phone,telegram,yandex,vk")
    p.add_argument("--vk-token", default=os.environ.get("VK_TOKEN", ""))
    p.add_argument("--tg-session", default=os.environ.get("TG_SESSION"))
    p.add_argument("--tg-api-id", default=os.environ.get("TG_API_ID"))
    p.add_argument("--tg-api-hash", default=os.environ.get("TG_API_HASH"))
    p.add_argument("--net", default="auto", choices=runner.NET_MODES)
    p.add_argument("--proxy", help="http://host:port для --net proxy")
    p.add_argument("--timeout", type=float, default=30)
    p.add_argument("--out", default="dossier.html")
    p.add_argument("--json", dest="json_out")
    p.add_argument("--no-cache", action="store_true")
    p.add_argument("--demo", action="store_true")
    return p.parse_args(argv)


def on_event(event):
    kind = event["kind"]
    if kind == "source_start":
        print(f"[{event['name']}] {event['title']} ...", flush=True)
    elif kind == "source_done":
        print(f"  +{event['added']} фактов", flush=True)
    elif kind == "log":
        print(f"  {LEVELS.get(event['level'], '.')} {event['text']}", flush=True)


def main(argv=None):
    args = parse_args(argv or sys.argv[1:])

    if args.demo:
        dossier = demo.build()
        print("демо:", report.save(args.out, report.render_html(dossier, "Сергей В.")))
        return 0

    try:
        config = runner.Config(
            phone=phonelib.normalize(args.phone) if args.phone else "",
            photo=args.photo or "", name=args.name or "", city=args.city or "",
            sources=[s.strip() for s in args.sources.split(",") if s.strip()],
            vk_token=args.vk_token, tg_session=args.tg_session,
            tg_api_id=args.tg_api_id or "", tg_api_hash=args.tg_api_hash or "",
            net=args.net, proxy=args.proxy or "", timeout=args.timeout,
            cache=not args.no_cache)
        config.check()
    except (runner.ConfigError, ValueError) as e:
        raise SystemExit(str(e))

    run = runner.Run(config).start()
    for event in run.follow():
        on_event(event)

    ranked = score.rank(run.dossier.facts, run.dossier)
    print(f"статус: {run.status}, профилей: {len(ranked)}, "
          f"фактов: {len(run.dossier.facts)}")
    for value, fact in ranked[:3]:
        print(f"  {value:5.1f}  {score.verdict(value):18} {fact.value}")

    print("досье:", report.save(args.out, run.html()))
    if args.json_out:
        print("json:", report.save(args.json_out, run.json()))
    return 0 if run.status == "done" else 1


if __name__ == "__main__":
    sys.exit(main())
