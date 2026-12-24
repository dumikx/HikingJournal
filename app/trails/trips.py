"""Expeditii: ture de mai multe zile, legate prin Trip.

Fiecare zi e un Trail obisnuit. Aici stau impartirea unui GPX unit pe zile,
gruparea turelor existente si asezarea pozelor in ziua in care au fost facute.
"""
import io
import json
from zoneinfo import ZoneInfo

from flask import (abort, current_app, flash, jsonify, redirect, render_template,
                   request, send_file, url_for)
from flask_login import current_user, login_required

from ..extensions import db
from ..gpx_utils import (match_photo_to_track, parse_gpx, split_gpx_by_gap,
                         track_window)
from ..models import Cost, Photo, Trail, Trip
from ..money import parse_lei
from ..storage import LocalStorage, new_key
from . import bp

MAX_DAYS = 30


def _tz():
    return ZoneInfo(current_app.config["LOCAL_TZ"])


def _storage():
    return current_app.extensions["storage"]


def own_trip(trip_id):
    """Expeditia ceruta, doar daca e a userului logat — altfel 404."""
    trip = db.session.get(Trip, trip_id)
    if trip is None or trip.user_id != current_user.id:
        abort(404)
    return trip


def read_object(key):
    """Bytes-ii unui obiect din storage (R2 sau disc local)."""
    st = _storage()
    if isinstance(st, LocalStorage):
        with open(st.path_for(key), "rb") as fh:
            return fh.read()
    return st.client.get_object(Bucket=st.bucket, Key=key)["Body"].read()


def delete_object(key):
    try:
        _storage().delete(key)
    except Exception:
        current_app.logger.exception("Nu am putut sterge obiectul %s", key)


# ---------- zilele unui GPX ----------

def parse_days(blobs):
    """GPX-uri (bytes) -> [{raw, stats, window}], in ordine cronologica."""
    days = []
    for raw in blobs:
        stats = parse_gpx(io.BytesIO(raw), current_app.config)
        days.append({"raw": raw, "stats": stats,
                     "window": track_window(stats["_points"], _tz())})
    if all(d["window"] for d in days):
        days.sort(key=lambda d: d["window"][0])
    return days


def uploaded_gpx():
    return [f.read() for f in request.files.getlist("gpx") if f and f.filename]


def split_by_gap(raw):
    return split_gpx_by_gap(raw, current_app.config["GPX_DAY_GAP_HOURS"])


def day_summary(day):
    s = day["stats"]
    return {
        "date": day["window"][0].strftime("%d.%m.%Y") if day["window"] else None,
        "distance_km": s["distance_km"], "ascent_m": s["ascent_m"],
        "duration_min": s["duration_min"],
    }


def apply_stats(trail, stats):
    for k in ("distance_km", "ascent_m", "descent_m", "elev_min_m", "elev_max_m",
              "duration_min", "moving_min", "start_lat", "start_lng"):
        setattr(trail, k, stats[k])
    trail.track_json = json.dumps(stats["track"])
    trail.profile_json = json.dumps(stats["profile"])


def store_gpx(trail, raw, filename="zi.gpx"):
    key = new_key(trail.id, "gpx", filename)
    _storage().put(key, raw, "application/gpx+xml")
    trail.gpx_key = key


def highest_index(days):
    return max(range(len(days)), key=lambda i: days[i]["stats"]["elev_max_m"])


# ---------- pozele pe zile ----------

def day_for(taken_at, windows):
    """Indexul zilei in care cade o poza: aceeasi data, altfel cea mai apropiata in timp."""
    if taken_at is None:
        return None
    known = [i for i, w in enumerate(windows) if w]
    if not known:
        return None

    def gap(i):
        start, end = windows[i]
        if start <= taken_at <= end:
            return 0
        return min(abs((taken_at - start).total_seconds()),
                   abs((taken_at - end).total_seconds()))

    same_date = [i for i in known
                 if windows[i][0].date() <= taken_at.date() <= windows[i][1].date()]
    return min(same_date or known, key=gap)


def place_photo(photo, points):
    """Asaza o poza pe traseul zilei, dupa ora ei. Pozitia veche ramane daca nu reuseste."""
    if not photo.taken_at or not points:
        return
    # offsetul zilei respective (ora de vara/iarna), nu cel fix din config
    offset = photo.taken_at.replace(tzinfo=_tz()).utcoffset().total_seconds() / 3600
    pos = match_photo_to_track(photo.taken_at, points, current_app.config, offset)
    if pos:
        photo.lat, photo.lng = pos
        photo.on_track = True


def assign_photos(photos, trails, days, old_points=None):
    """Muta pozele la ziua lor. Fara data EXIF raman unde sunt.

    Doar randul din DB se schimba; obiectele din storage nu se ating.
    `old_points`: punctele GPX-ului unit. O poza care sta exact pe un punct de
    acolo a fost asezata dupa ora, deci o reasezam pe GPX-ul zilei. Pozitiile
    venite din GPS-ul telefonului nu se schimba.
    """
    windows = [d["window"] for d in days]
    old = {(round(p[0], 7), round(p[1], 7)) for p in old_points or ()}
    for p in photos:
        i = day_for(p.taken_at, windows)
        if i is None:
            continue
        p.trail_id = trails[i].id
        if p.lat is None or (round(p.lat, 7), round(p.lng, 7)) in old:
            place_photo(p, days[i]["stats"]["_points"])


def distribute_in_trip(trip, photos):
    """Pozele urcate pentru toata expeditia: fiecare la ziua ei."""
    trails, days = [], []
    for t in trip.days:
        if not t.gpx_key:
            continue
        try:
            days += parse_days([read_object(t.gpx_key)])
            trails.append(t)
        except Exception:
            current_app.logger.exception("Nu am putut reciti GPX-ul turei %s", t.id)
    if days:
        assign_photos(photos, trails, days)


# ---------- legarea turelor ----------

def detach(trail):
    """Scoate tura din expeditie. O expeditie ramasa goala se sterge."""
    trip = trail.trip
    if trip is None:
        return
    trail.trip = None
    db.session.flush()
    db.session.refresh(trip)
    if not trip.days:
        # costurile expeditiei nu se pierd: trec pe ultima tura scoasa
        _move_costs(trip, trail)
        db.session.delete(trip)


def _move_costs(trip, trail):
    last = max((c.position for c in trail.costs), default=0)
    for c in list(trip.costs):
        last += 1
        db.session.add(Cost(trail_id=trail.id, label=c.label,
                            amount_bani=c.amount_bani, position=last))


def update_trip_from_form(trail):
    """Campul "Expeditie" din Editeaza: gol, id-ul uneia existente sau "new"."""
    if "trip_id" not in request.form:
        return
    raw = request.form["trip_id"]
    if raw == "new":
        name = request.form.get("trip_name", "").strip()
        if not name:
            flash("Expediția nouă are nevoie de un nume — am lăsat tura cum era.")
            return
        target = Trip(user_id=current_user.id, name=name[:200])
        db.session.add(target)
    elif raw:
        if not raw.isdigit():
            abort(400)
        target = own_trip(int(raw))
    else:
        target = None
    if target is trail.trip:
        return
    detach(trail)
    trail.trip = target


def user_trips():
    trips = Trip.query.filter_by(user_id=current_user.id).all()
    return sorted(trips, key=lambda t: (t.date is not None, t.date), reverse=True)


# ---------- impartirea unei ture existente ----------

@bp.route("/trail/<int:trail_id>/split", methods=["GET", "POST"])
@login_required
def split(trail_id):
    from .routes import _own_trail

    trail = _own_trail(trail_id)
    if request.method == "GET":
        if trail.trip_id:
            return redirect(url_for("trails.trip_detail", trip_id=trail.trip_id))
        return render_template("split.html", trail=trail)

    if trail.trip_id:
        return jsonify(error="Tura face deja parte dintr-o expediție."), 400

    old_raw = None
    if trail.gpx_key:
        try:
            old_raw = read_object(trail.gpx_key)
        except Exception:
            current_app.logger.exception("Nu am putut reciti GPX-ul turei %s", trail.id)

    blobs = uploaded_gpx()
    if not blobs:
        if old_raw is None:
            return jsonify(error="Alege GPX-urile zilelor."), 400
        blobs = split_by_gap(old_raw)
        if len(blobs) < 2:
            return jsonify(error="GPX-ul turei nu are nicio pauză lungă, deci nu știu unde "
                                 "se termină o zi. Alege GPX-urile originale, câte unul "
                                 "pe zi."), 400
    if not 2 <= len(blobs) <= MAX_DAYS:
        return jsonify(error="Alege cel puțin două GPX-uri, câte unul pe zi."), 400
    try:
        days = parse_days(blobs)
    except Exception as e:
        return jsonify(error=f"GPX invalid: {e}"), 400
    if not all(d["window"] for d in days):
        return jsonify(error="Un GPX nu are ore, deci nu pot împărți pozele pe zile."), 400

    windows = [d["window"] for d in days]
    photos = list(trail.photos)

    if request.form.get("action") != "apply":
        out = [dict(day_summary(d), photos=0) for d in days]
        undated = 0
        for p in photos:
            i = day_for(p.taken_at, windows)
            if i is None:
                undated += 1
            out[i or 0]["photos"] += 1
        km = round(sum(d["distance_km"] for d in out), 2)
        off = trail.distance_km and abs(km - trail.distance_km) > 0.1 * trail.distance_km
        return jsonify(
            days=out, undated=undated,
            total={"distance_km": km, "ascent_m": sum(d["ascent_m"] for d in out)},
            current={"distance_km": trail.distance_km, "ascent_m": trail.ascent_m},
            warning="Distanța totală diferă cu peste 10% față de tura actuală. "
                    "Verifică dacă ai ales fișierele potrivite." if off else None,
        )

    old_points = None
    if old_raw:
        try:
            old_points = parse_gpx(io.BytesIO(old_raw), current_app.config)["_points"]
        except Exception:
            current_app.logger.exception("GPX-ul vechi al turei %s e ilizibil", trail.id)

    base = trail.title
    trip = Trip(user_id=trail.user_id, name=base, source_gpx_key=trail.gpx_key)
    db.session.add(trip)

    # prima zi e chiar tura existenta: pastreaza id-ul, notitele si costurile
    trails = [trail]
    for d in days[1:]:
        t = Trail(user_id=trail.user_id, title=base, date=d["window"][0].date(),
                  massif=trail.massif, marcaj=trail.marcaj, season=trail.season)
        db.session.add(t)
        trails.append(t)

    # varful si corectia de altitudine merg la ziua cea mai inalta
    top = trails[highest_index(days)]
    if top is not trail:
        top.peak, trail.peak = trail.peak, None
        top.elev_max_override, trail.elev_max_override = trail.elev_max_override, None

    for i, (t, d) in enumerate(zip(trails, days), 1):
        t.trip = trip
        t.title = f"{base[:185]} — Ziua {i}"
        t.date = d["window"][0].date()
        apply_stats(t, d["stats"])
    db.session.flush()  # avem nevoie de id-uri pentru cheile de storage

    for t, d in zip(trails, days):
        store_gpx(t, d["raw"])
    assign_photos(photos, trails, days, old_points)
    db.session.commit()
    flash(f"Tură împărțită în {len(days)} zile.")
    return jsonify(redirect=url_for("trails.trip_detail", trip_id=trip.id))


# ---------- pagina expeditiei ----------

@bp.route("/trip/<int:trip_id>")
@login_required
def trip_detail(trip_id):
    trip = own_trip(trip_id)
    st = _storage()
    days, photos = [], []
    for n, t in enumerate(trip.days, 1):
        days.append({
            "n": n, "date": t.date.strftime("%d.%m.%Y"), "track": t.track,
            "profile": t.profile, "url": url_for("trails.detail", trail_id=t.id),
        })
        for p in t.photos:
            photos.append({
                "id": p.id, "day": n, "url": st.url(p.key),
                "orig_url": st.url(p.original_key or p.key),
                "lat": p.lat, "lng": p.lng,
                "taken_at": p.taken_at.strftime("%H:%M") if p.taken_at else None,
            })
    return render_template("trip.html", trip=trip, days=days, photos=photos)


@bp.route("/trip/<int:trip_id>/edit", methods=["POST"])
@login_required
def trip_edit(trip_id):
    trip = own_trip(trip_id)
    trip.name = request.form.get("name", "").strip()[:200] or trip.name
    trip.notes = request.form.get("notes", "").strip() or None
    db.session.commit()
    flash("Expediție actualizată.")
    return redirect(url_for("trails.trip_detail", trip_id=trip.id))


@bp.route("/trip/<int:trip_id>/dissolve", methods=["POST"])
@login_required
def trip_dissolve(trip_id):
    """Desface legatura; zilele raman ture de sine statatoare, cu pozele lor."""
    trip = own_trip(trip_id)
    days = list(trip.days)
    if days:
        _move_costs(trip, days[0])
        if trip.notes:
            days[0].notes = "\n\n".join(filter(None, (trip.notes, days[0].notes)))
    for t in days:
        t.trip = None
    db.session.flush()
    db.session.refresh(trip)
    db.session.delete(trip)
    db.session.commit()
    flash("Expediție desfăcută — zilele au rămas ture separate.")
    return redirect(url_for("trails.index"))


@bp.route("/trip/<int:trip_id>/source.gpx")
@login_required
def trip_source_gpx(trip_id):
    trip = own_trip(trip_id)
    if not trip.source_gpx_key:
        abort(404)
    st = _storage()
    if isinstance(st, LocalStorage):
        return send_file(st.path_for(trip.source_gpx_key), as_attachment=True,
                         download_name=f"{trip.name}.gpx")
    return redirect(st.url(trip.source_gpx_key))


@bp.route("/trip/<int:trip_id>/costs", methods=["POST"])
@login_required
def trip_add_cost(trip_id):
    trip = own_trip(trip_id)
    label = (request.form.get("label") or "").strip()
    bani = parse_lei(request.form.get("amount"))
    if not label or bani is None:
        flash("Scrie o denumire și o sumă validă.")
    else:
        last = max((c.position for c in trip.costs), default=0)
        db.session.add(Cost(trip_id=trip.id, label=label[:120],
                            amount_bani=bani, position=last + 1))
        db.session.commit()
    return redirect(url_for("trails.trip_detail", trip_id=trip.id) + "#costuri")


@bp.route("/trail/<int:trail_id>/photos/move", methods=["POST"])
@login_required
def move_photos(trail_id):
    """Muta poze intr-o alta zi a aceleiasi expeditii."""
    from .routes import _gpx_points, _own_trail

    trail = _own_trail(trail_id)
    data = request.get_json(silent=True) or {}
    ids, target_id = data.get("photo_ids"), data.get("target_id")
    if not isinstance(ids, list) or not 0 < len(ids) <= 500 \
            or not all(isinstance(i, int) for i in ids) or not isinstance(target_id, int):
        return jsonify(error="Trimite pozele și ziua în care le muți."), 400
    target = _own_trail(target_id)
    if target.id == trail.id or not trail.trip_id or target.trip_id != trail.trip_id:
        return jsonify(error="Pozele se pot muta doar între zilele aceleiași expediții."), 400

    photos = Photo.query.filter(Photo.trail_id == trail.id, Photo.id.in_(ids)).all()
    points = None
    if any(p.lat is None and p.taken_at for p in photos):
        points = _gpx_points(target)
    for p in photos:
        p.trail_id = target.id
        if p.lat is None:
            place_photo(p, points)
    db.session.commit()
    return jsonify(moved=len(photos))
