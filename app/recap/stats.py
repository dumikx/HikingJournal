"""Statisticile pentru recap — calcul pur, fara Flask, fara DB.

Primeste o lista de Trail (sau orice obiect cu aceleasi atribute) si intoarce
un dict cu tot ce afiseaza pagina si imaginile. Turele sunt putine (zeci,
nu mii), deci agregam in Python, nu in SQL — mai simplu si portabil
intre SQLite (local) si Postgres (Railway).
"""
from collections import Counter

EVEREST_M = 8849
MOLDOVEANU_M = 2544
MARATON_KM = 42.195
PRAG_2500_M = 2500

LUNI = ["ian", "feb", "mar", "apr", "mai", "iun",
        "iul", "aug", "sep", "oct", "nov", "dec"]
LUNI_LUNG = ["ianuarie", "februarie", "martie", "aprilie", "mai", "iunie",
             "iulie", "august", "septembrie", "octombrie", "noiembrie", "decembrie"]


def _pct(now, before):
    """Diferenta procentuala fata de perioada anterioara; None daca nu are sens."""
    if not before:
        return None
    return round((now - before) * 100 / before)


def _record(trails, key):
    """Tura cu valoarea maxima pentru `key`, ignorand lipsurile. None daca nu exista."""
    have = [t for t in trails if key(t)]
    return max(have, key=key) if have else None


def _peak_name(t):
    return (t.peak or "").strip() or t.title


def _outings(trails):
    """Iesirile pe munte: zilele aceleiasi expeditii conteaza ca o singura tura.

    Intoarce [(iesire, prima_zi)], unde iesire e Trip sau Trail (au aceleasi atribute).
    """
    seen, out = set(), []
    for t in trails:
        trip = getattr(t, "trip", None)
        if trip is None:
            out.append((t, t))
        elif trip.id not in seen:
            seen.add(trip.id)
            out.append((trip, t))
    return out


def compute(trails, prev_trails=None):
    trails = sorted(trails, key=lambda t: t.date)
    outings = _outings(trails)
    n = len(outings)
    km = sum(t.distance_km or 0 for t in trails)
    ascent = sum(t.ascent_m or 0 for t in trails)
    descent = sum(t.descent_m or 0 for t in trails)
    dur_min = sum(t.duration_min or 0 for t in trails)
    moving_min = sum(t.moving_min or 0 for t in trails)

    # un masiv se numara o data pe iesire, oricate zile a durat
    massifs = Counter(m for _, m in dict.fromkeys(
        (("trip", t.trip_id) if getattr(t, "trip_id", None) else ("trail", t.id),
         (t.massif or "").strip())
        for t in trails) if m)
    peaks = []
    for t in trails:
        p = (t.peak or "").strip()
        if p and p not in peaks:
            peaks.append(p)

    # varfuri peste 2500 m: dupa altitudinea afisata (cu corectia manuala),
    # numite dupa campul "varf", altfel dupa titlul turei
    over_2500 = []
    for t in trails:
        if (t.elev_max_display or 0) >= PRAG_2500_M:
            name = _peak_name(t)
            if name not in over_2500:
                over_2500.append(name)

    seasons = Counter(first.season_display for _, first in outings)
    months_count = [0] * 12
    months_ascent = [0] * 12
    for _, first in outings:
        months_count[first.date.month - 1] += 1
    for t in trails:
        months_ascent[t.date.month - 1] += t.ascent_m or 0
    best_month = max(range(12), key=lambda i: (months_ascent[i], months_count[i])) if n else None

    highest = _record(trails, lambda t: t.elev_max_display or 0)
    # lungimea si urcarea: pe iesire intreaga; "cea mai lunga zi" ramane pe zile
    whole = [o for o, _ in outings]
    longest = _record(whole, lambda t: t.distance_km or 0)
    steepest = _record(whole, lambda t: t.ascent_m or 0)
    longest_time = _record(trails, lambda t: t.duration_min or 0)

    s = {
        "count": n,
        "days": len({t.date for t in trails}),
        "km": round(km, 1),
        "ascent": ascent,
        "descent": descent,
        "hours": round(dur_min / 60),
        "moving_hours": round(moving_min / 60),
        "everest": ascent / EVEREST_M,
        "moldoveanu": ascent / MOLDOVEANU_M,
        "marathons": km / MARATON_KM,
        "massifs": massifs.most_common(),
        "peaks": peaks,
        "over_2500": over_2500,
        "winter": seasons.get("iarna", 0),
        "summer": seasons.get("vara", 0),
        "months_count": months_count,
        "months_ascent": months_ascent,
        "best_month": best_month,
        "highest": highest,
        "longest": longest,
        "steepest": steepest,
        "longest_time": longest_time,
        "first": trails[0] if trails else None,
        "last": trails[-1] if trails else None,
        "tracks": [t.track for t in trails if t.track_json],
        "years": sorted({t.date.year for t in trails}),
        "delta": None,
    }

    if prev_trails:
        p_km = sum(t.distance_km or 0 for t in prev_trails)
        p_asc = sum(t.ascent_m or 0 for t in prev_trails)
        s["delta"] = {
            "count": _pct(n, len(_outings(prev_trails))),
            "km": _pct(km, p_km),
            "ascent": _pct(ascent, p_asc),
        }
    return s


def fmt_int(n):
    """12345 -> '12 345' (spatiu ca separator de mii, ca in romana)."""
    return f"{int(round(n)):,}".replace(",", " ")


def fmt_dec(x, nd=1):
    """2.34 -> '2,3' (virgula zecimala)."""
    return f"{x:.{nd}f}".replace(".", ",")


def fmt_hm(minutes):
    if not minutes:
        return "–"
    return f"{minutes // 60}h{minutes % 60:02d}"
