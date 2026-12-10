"""Dossier rendering: JSON for machines, HTML for a human."""
import html
import json
import os
from datetime import datetime

from . import model, score

CSS = """
:root{--ink:#14161a;--dim:#6b7280;--line:#e5e7eb;--hot:#b91c1c;--cool:#1d4ed8}
*{box-sizing:border-box}
body{margin:0;padding:32px;font:15px/1.5 -apple-system,Segoe UI,Roboto,sans-serif;color:var(--ink);background:#fafafa}
main{max-width:900px;margin:0 auto}
h1{font-size:26px;margin:0 0 4px}h2{font-size:15px;text-transform:uppercase;letter-spacing:.08em;color:var(--dim);margin:32px 0 8px}
.sub{color:var(--dim);margin-bottom:24px}
.card{background:#fff;border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin:8px 0}
.hot{border-left:4px solid var(--hot)}
.k{color:var(--dim);font-size:13px}
a{color:var(--cool);word-break:break-all}
.row{display:flex;gap:10px;align-items:baseline;justify-content:space-between}
.cf{font:12px ui-monospace,monospace;color:var(--dim);white-space:nowrap}
.t{font-weight:600}
.p{font-size:12px;color:var(--dim);margin-top:2px;word-break:break-word}
.miss{color:var(--dim)}
.foot{margin-top:32px;color:var(--dim);font-size:12px}
"""


def esc(value):
    return html.escape(str(value), quote=True)


def _card(label, fact, cls=""):
    return (
        f'<div class="card {cls}"><div class="row"><div>'
        f'<div class="k">{esc(label)}</div>'
        f'<div class="t">{esc(fact.value if fact.kind != model.FRIEND else fact.value)}</div>'
        f"</div><div class=\"cf\">{fact.confidence:.0%}</div></div>"
        f'<div class="p">{esc(fact.source)}{" · " + esc(fact.note) if fact.note else ""}'
        f' · <a href="{esc(fact.url)}" rel="noopener">{esc(fact.url)}</a></div></div>'
        if fact.url else
        f'<div class="card {cls}"><div class="row"><div>'
        f'<div class="k">{esc(label)}</div><div class="t">{esc(fact.value)}</div></div>'
        f'<div class="cf">{fact.confidence:.0%}</div></div>'
        f'<div class="p">{esc(fact.source)}{" · " + esc(fact.note) if fact.note else ""}</div></div>'
    )


def render_html(dossier, expected_name="", generated=None):
    stamp = (generated or datetime.now()).strftime("%Y-%m-%d %H:%M")
    subj = dossier.subject
    parts = [f"<h1>{esc(subj.name or 'Досье')}</h1>",
             f'<div class="sub">{esc(subj.line())} · собрано {stamp}</div>']

    profiles = score.rank(dossier.facts, dossier, expected_name)
    parts.append("<h2>Найденные профили</h2>")
    if profiles:
        for value, fact in profiles:
            parts.append(_card(score.verdict(value), fact,
                               "hot" if value >= 45 else ""))
    else:
        parts.append('<div class="card miss">ничего не найдено</div>')

    pressure = dossier.pressure()
    parts.append("<h2>Точки давления</h2>")
    if pressure:
        for label, fact in pressure:
            parts.append(_card(label, fact, "hot"))
    else:
        parts.append('<div class="card miss">окружение не собрано</div>')

    for kind, title in ((model.REGION, "Телефон"), (model.OPERATOR, "Оператор")):
        rows = dossier.of(kind)
        if rows:
            parts.append(f"<h2>{title}</h2>")
            parts += [_card(title, f) for f in rows]

    noise = dossier.of(model.ERROR, model.MISS, model.NOTE)
    if noise:
        parts.append("<h2>Ход сбора</h2>")
        parts += [_card("—", f) for f in noise]

    parts.append(f'<div class="foot">фактов: {len(dossier.facts)} · '
                 f'источники: {esc(", ".join(sorted({f.source for f in dossier.facts})))}'
                 f" · данные открытые, совпадения вероятностные</div>")
    return ("<!doctype html><meta charset=utf-8>"
            "<meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>Досье {esc(subj.name or subj.phone)}</title>"
            f"<style>{CSS}</style><main>{''.join(parts)}</main>")


def render_json(dossier):
    return json.dumps({
        "subject": vars(dossier.subject),
        "facts": [vars(f) for f in dossier.facts],
        "pressure": [(label, f.value) for label, f in dossier.pressure()],
    }, ensure_ascii=False, indent=2, default=str)


def save(path, content):
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    return os.path.abspath(path)
