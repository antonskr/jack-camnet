"""Subject, facts and the dossier built around them."""
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

# Fact kinds. Sources add facts, the report groups them.
PHONE = "phone"
REGION = "region"
OPERATOR = "operator"
PROFILE = "profile"
NAME = "name"
CITY = "city"
AGE = "age"
WORK = "work"
SPOUSE = "spouse"
FRIEND = "friend"
GROUP = "group"
PHOTO_MATCH = "photo_match"
MESSENGER = "messenger"
NOTE = "note"
MISS = "miss"          # source worked but found nothing
ERROR = "error"        # source failed

PROFILE_KINDS = (PROFILE, PHOTO_MATCH, MESSENGER)


@dataclass
class Fact:
    kind: str
    value: str
    source: str
    url: str = ""
    confidence: float = 0.5
    note: str = ""
    data: Dict[str, Any] = field(default_factory=dict)

    def __str__(self):
        return f"{self.kind}:{self.value}"


@dataclass
class Subject:
    phone: str = ""
    photo: str = ""
    name: str = ""
    city: str = ""

    def line(self):
        bits = [b for b in (self.name, self.city, self.phone, self.photo) if b]
        return " / ".join(bits) or "без входных данных"

    def empty(self):
        return not (self.phone or self.photo or self.name)


class Dossier:
    def __init__(self, subject: Subject):
        self.subject = subject
        self.facts: List[Fact] = []
        self.started = None

    def add(self, kind, value, source, **kw):
        """Add a fact, merging exact duplicates."""
        value = (value or "").strip()
        if not value:
            return None
        for f in self.facts:
            if f.kind == kind and f.value.lower() == value.lower():
                f.confidence = max(f.confidence, kw.get("confidence", f.confidence))
                return f
        fact = Fact(kind=kind, value=value, source=source,
                    url=kw.get("url", ""), confidence=kw.get("confidence", 0.5),
                    note=kw.get("note", ""), data=kw.get("data", {}))
        self.facts.append(fact)
        return fact

    def of(self, *kinds):
        return [f for f in self.facts if f.kind in kinds]

    def value(self, kind, default=""):
        found = self.of(kind)
        return found[0].value if found else default

    def profiles(self):
        return sorted(self.of(*PROFILE_KINDS), key=lambda f: -f.confidence)

    def pressure(self):
        """Points to press on, strongest first: spouse, work, city, friends."""
        plan = [(SPOUSE, "жена/партнёр"), (WORK, "место работы"),
                (CITY, "город"), (FRIEND, "друзья"), (GROUP, "интересы")]
        points = []
        for kind, label in plan:
            for fact in self.of(kind):
                points.append((label, fact))
        return points

    def summary(self):
        return {
            "subject": {"phone": self.subject.phone, "name": self.subject.name,
                        "city": self.subject.city, "photo": bool(self.subject.photo)},
            "counts": {k: len(self.of(k)) for k in
                       (PHONE, PROFILE, PHOTO_MATCH, SPOUSE, WORK, FRIEND, ERROR)},
            "top": [{"source": f.source, "value": f.value, "confidence": f.confidence}
                    for f in self.profiles()[:3]],
        }
