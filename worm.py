#!/usr/bin/env python3
"""Entry point: lab, C2, seed, demo.

    python3 worm.py demo --victims 4 --open     # everything at once
    python3 worm.py serve --port 8901           # only C2
    python3 worm.py seed --c2 http://127.0.0.1:8901 --targets 127.0.0.1:2300
"""
import sys

from worm import c2, demo, lab, payload, seed


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    commands = {"demo": demo.main, "serve": c2.main, "lab": lab.main,
                "seed": seed.main, "pack": payload.main}
    if not argv or argv[0] not in commands:
        print(__doc__.strip())
        return 2
    return commands[argv[0]](argv[1:])


if __name__ == "__main__":
    sys.exit(main())
