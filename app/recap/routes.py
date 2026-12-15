"""Recap-ul anual (si total), ca pagina + imagini PNG pentru Instagram.

/recap                      -> anul curent (sau ultimul an cu ture)
/recap/<an> | /recap/total  -> pagina cu slide-urile
/recap/<an>/<n>.png         -> slide-ul n; ?format=post (4:5) | story (9:16)
/recap/<an>.zip             -> toate slide-urile intr-o arhiva
"""
import io
import zipfile
from datetime import date

from flask import abort, make_response, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from ..models import Trail
from . import bp, render
from .stats import LUNI_LUNG, compute, fmt_dec, fmt_int

FORMATS = ("post", "story")


def _all_trails():
    return (Trail.query.filter_by(user_id=current_user.id)
            .order_by(Trail.date).all())


def _build(period):
    """(stats, ctx, years) pentru 'total' sau un an. abort(404) la perioada invalida."""
    trails = _all_trails()
    years = sorted({t.date.year for t in trails})

    if period == "total":
        sel = trails
        prev = None
        if years:
            span = str(years[0]) if len(years) == 1 else f"{years[0]}–{years[-1]}"
        else:
            span = ""
        ctx = {
            "period": "TOTAL", "period_short": "TOTAL",
            "subtitle": f"{span} PE MUNTE".strip(), "is_year": False,
            "prev_label": None, "title": "Recap total",
        }
        by_year = {y: 0 for y in range(years[0], years[-1] + 1)} if years else {}
        for t in trails:
            by_year[t.date.year] += t.ascent_m or 0
        ctx["by_year"] = sorted(by_year.items())
    else:
        if not period.isdigit():
            abort(404)
        year = int(period)
        sel = [t for t in trails if t.date.year == year]
        prev = [t for t in trails if t.date.year == year - 1]
        ctx = {
            "period": str(year), "period_short": str(year), "subtitle": "PE MUNTE",
            "is_year": True, "prev_label": str(year - 1), "by_year": [],
            "title": f"Recap {year}",
        }

    s = compute(sel, prev_trails=prev or None)
    ctx["month_names"] = LUNI_LUNG
    ctx["ridge_trail"] = s["highest"]
    return s, ctx, years


def _fmt():
    f = request.args.get("format", "post")
    return f if f in FORMATS else "post"


@bp.route("/recap")
@login_required
def index():
    years = {t.date.year for t in _all_trails()}
    this_year = date.today().year
    year = this_year if (this_year in years or not years) else max(years)
    return redirect(url_for("recap.page", period=str(year)))


@bp.route("/recap/<period>")
@login_required
def page(period):
    s, ctx, years = _build(period)
    fmt = _fmt()
    slides = []
    if s["count"]:
        slides = [
            url_for("recap.slide", period=period, n=i, format=fmt)
            for i in range(1, render.slide_count() + 1)
        ]
    summary = None
    if s["count"]:
        summary = (f"{s['count']} ture · {fmt_int(s['km'])} km · "
                   f"{fmt_int(s['ascent'])} m urcare = {fmt_dec(s['everest'])} × Everest")
    return render_template(
        "recap.html", s=s, ctx=ctx, years=years, period=period, fmt=fmt,
        slides=slides, summary=summary,
        zip_url=url_for("recap.archive", period=period, format=fmt),
    )


@bp.route("/recap/<period>/<int:n>.png")
@login_required
def slide(period, n):
    if not 1 <= n <= render.slide_count():
        abort(404)
    s, ctx, _ = _build(period)
    if not s["count"]:
        abort(404)
    fmt = _fmt()
    resp = make_response(render.render(n, s, ctx, fmt))
    resp.headers["Content-Type"] = "image/png"
    resp.headers["Cache-Control"] = "private, max-age=300"
    if request.args.get("dl"):
        resp.headers["Content-Disposition"] = (
            f'attachment; filename="recap-{period}-{fmt}-{n}.png"')
    return resp


@bp.route("/recap/<period>.zip")
@login_required
def archive(period):
    s, ctx, _ = _build(period)
    if not s["count"]:
        abort(404)
    fmt = _fmt()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as zf:  # PNG e deja comprimat
        for i in range(1, render.slide_count() + 1):
            zf.writestr(f"recap-{period}-{fmt}-{i}.png", render.render(i, s, ctx, fmt))
    resp = make_response(buf.getvalue())
    resp.headers["Content-Type"] = "application/zip"
    resp.headers["Content-Disposition"] = f'attachment; filename="recap-{period}-{fmt}.zip"'
    return resp
