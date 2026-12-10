"""Ranking: how likely a found profile is the same person we started from.

Everything here is heuristic. The point is not precision, it is ordering:
the operator must see the plausible profile first and the namesakes last.
"""
CITY_HIT = 30
OPERATOR_HIT = 5
PHONE_IN_PROFILE = 45
FACE_MATCH = 40
NAME_HIT = 20
AGE_PLAUSIBLE = 10
RELATIVE_HIT = 15
MUTUAL_FRIENDS = 8
NO_NAME = -15


def score(fact, dossier, expected_name=""):
    """Score one profile fact 0..100."""
    total = 0.0
    expected_city = dossier.subject.city.lower().strip()
    expected_name = (expected_name or dossier.subject.name).lower().strip()

    if fact.kind in ("photo_match", "messenger"):
        total += FACE_MATCH
    if fact.data.get("phone"):
        total += PHONE_IN_PROFILE
    city = (fact.data.get("city") or "").lower()
    if city and expected_city and city == expected_city:
        total += CITY_HIT
    elif city and expected_city and expected_city in city:
        total += CITY_HIT // 2
    name = (fact.data.get("name") or "").lower()
    if name and expected_name:
        parts = [p for p in expected_name.split() if len(p) > 2]
        total += NAME_HIT * sum(1 for p in parts if p in name) / max(len(parts), 1)
    elif not name:
        total += NO_NAME
    age = fact.data.get("age")
    if isinstance(age, int) and 14 <= age <= 90:
        total += AGE_PLAUSIBLE
    total += RELATIVE_HIT * min(len(fact.data.get("relatives", [])), 1)
    total += MUTUAL_FRIENDS * min(fact.data.get("mutual", 0), 3)
    total += OPERATOR_HIT if fact.data.get("operator") else 0
    return max(0.0, min(100.0, total))


def rank(facts, dossier, expected_name=""):
    scored = []
    for fact in facts:
        if fact.kind not in ("profile", "photo_match", "messenger"):
            continue
        scored.append((score(fact, dossier, expected_name), fact))
    scored.sort(key=lambda pair: -pair[0])
    return scored


def verdict(value):
    if value >= 70:
        return "почти наверняка он"
    if value >= 45:
        return "вероятно он"
    if value >= 25:
        return "возможно он"
    return "однофамилец / случайное"
