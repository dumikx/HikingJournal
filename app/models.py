import json
from datetime import datetime, timezone

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db, login_manager


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)

    def set_password(self, password: str):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


def _spark_points(prof, w, h, pad):
    """Puncte SVG polyline pentru mini-profilul de elevatie de pe card."""
    es = prof.get("e") or []
    if len(es) < 2:
        return ""
    lo, hi = min(es), max(es)
    span = (hi - lo) or 1
    n = len(es)
    pts = []
    for i, e in enumerate(es):
        x = pad + i * (w - 2 * pad) / (n - 1)
        y = h - pad - (e - lo) * (h - 2 * pad) / span
        pts.append(f"{x:.1f},{y:.1f}")
    return " ".join(pts)


class Trip(db.Model):
    """Expeditie: leaga mai multe ture (zile) la un loc.

    Fiecare zi ramane un Trail obisnuit, cu GPX-ul ei. Totalurile se calculeaza
    din zile si nu se salveaza, ca sa nu se numere nimic de doua ori.
    Atributele au aceleasi nume ca la Trail, ca recap-ul sa le trateze la fel.
    """
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    name = db.Column(db.String(200), nullable=False)
    notes = db.Column(db.Text)
    # GPX-ul unit din care a fost impartita expeditia; pastrat ca rezerva
    source_gpx_key = db.Column(db.String(300))
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )

    days = db.relationship(
        "Trail", back_populates="trip", lazy=True, order_by="Trail.date, Trail.id",
    )
    costs = db.relationship(
        "Cost", back_populates="trip", cascade="all, delete-orphan", lazy=True,
        order_by="Cost.position",
    )

    def _sum(self, attr):
        return sum(getattr(t, attr) or 0 for t in self.days)

    @property
    def title(self):
        return self.name

    @property
    def date(self):
        return self.days[0].date if self.days else None

    @property
    def date_end(self):
        return self.days[-1].date if self.days else None

    @property
    def distance_km(self):
        return round(self._sum("distance_km"), 2)

    @property
    def ascent_m(self):
        return self._sum("ascent_m")

    @property
    def descent_m(self):
        return self._sum("descent_m")

    @property
    def duration_min(self):
        """Suma zilelor, deci fara noptile dintre ele."""
        return self._sum("duration_min") or None

    @property
    def moving_min(self):
        return self._sum("moving_min") or None

    @property
    def elev_min_m(self):
        return min((t.elev_min_m for t in self.days if t.elev_min_m is not None), default=None)

    @property
    def elev_max_display(self):
        return max((t.elev_max_display for t in self.days
                    if t.elev_max_display is not None), default=None)

    @property
    def massif(self):
        return " · ".join(dict.fromkeys(t.massif for t in self.days if t.massif)) or None

    @property
    def peak(self):
        return " · ".join(dict.fromkeys(t.peak for t in self.days if t.peak)) or None

    @property
    def season(self):
        return self.days[0].season if self.days else None

    @property
    def season_display(self):
        return self.days[0].season_display if self.days else None

    @property
    def photo_count(self):
        return sum(len(t.photos) for t in self.days)

    @property
    def cost_total_bani(self):
        return (sum(c.amount_bani for c in self.costs)
                + sum(t.cost_total_bani for t in self.days))

    @property
    def profile(self):
        """Profilurile zilelor cap la cap, reesantionate uniform pe distanta."""
        ds, es, offset = [], [], 0.0
        for t in self.days:
            p = t.profile
            if len(p["d"]) < 2:
                continue
            ds += [offset + x for x in p["d"]]
            es += p["e"]
            offset = ds[-1]
        if len(ds) < 2 or not offset:
            return {"d": [], "e": []}
        n, j, out_d, out_e = 200, 0, [], []
        for k in range(n):
            target = offset * k / (n - 1)
            while j < len(ds) - 1 and ds[j + 1] < target:
                j += 1
            out_d.append(round(target, 3))
            out_e.append(es[j])
        return {"d": out_d, "e": out_e}

    def spark_points(self, w=160, h=36, pad=2):
        return _spark_points(self.profile, w, h, pad)


class Trail(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    # NULL = tura de o zi; altfel, ziua unei expeditii (ordinea vine din data)
    trip_id = db.Column(
        db.Integer, db.ForeignKey("trip.id", name="fk_trail_trip_id"), index=True
    )
    title = db.Column(db.String(200), nullable=False)
    date = db.Column(db.Date, nullable=False, index=True)
    massif = db.Column(db.String(100))          # ex: Retezat
    peak = db.Column(db.String(200))            # ex: Peleaga 2509m
    marcaj = db.Column(db.String(30))           # banda_rosie, cruce_albastra...
    # "iarna" / "vara" setat manual; NULL = dedus din data (vezi season_display)
    season = db.Column(db.String(10))

    # statistici calculate din GPX
    distance_km = db.Column(db.Float)
    ascent_m = db.Column(db.Integer)
    descent_m = db.Column(db.Integer)
    elev_min_m = db.Column(db.Integer)
    elev_max_m = db.Column(db.Integer)
    # corectie manuala de afisare: GPS-ul subestimeaza cota varfurilor;
    # datele din GPX raman neatinse, doar afisarea foloseste valoarea asta
    elev_max_override = db.Column(db.Integer)
    duration_min = db.Column(db.Integer)        # cap-coada
    moving_min = db.Column(db.Integer)          # doar in miscare

    start_lat = db.Column(db.Float)
    start_lng = db.Column(db.Float)
    track_json = db.Column(db.Text)             # [[lat,lng],...] simplificat
    profile_json = db.Column(db.Text)           # {"d":[km...], "e":[m...]}
    gpx_key = db.Column(db.String(300))         # GPX-ul original in storage

    notes = db.Column(db.Text)

    # share-later, fara migrare de schema (privat implicit)
    is_public = db.Column(db.Boolean, default=False, nullable=False)
    public_slug = db.Column(db.String(64), unique=True)

    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )

    trip = db.relationship("Trip", back_populates="days")
    photos = db.relationship(
        "Photo", backref="trail", cascade="all, delete-orphan", lazy=True,
        order_by="Photo.taken_at",
    )
    costs = db.relationship(
        "Cost", backref="trail", cascade="all, delete-orphan", lazy=True,
        order_by="Cost.position",
    )
    lessons = db.relationship(
        "Lesson", backref="trail", cascade="all, delete-orphan", lazy=True,
        order_by="Lesson.position",
    )

    @property
    def cost_total_bani(self):
        return sum(c.amount_bani for c in self.costs)

    @property
    def elev_max_display(self):
        """Altitudinea maxima de afisat: corectia manuala, altfel cea din GPX."""
        return self.elev_max_override if self.elev_max_override is not None else self.elev_max_m

    @property
    def season_display(self):
        """Sezonul afisat: alegerea manuala, altfel din data (noiembrie–aprilie = iarna)."""
        if self.season in ("iarna", "vara"):
            return self.season
        if self.date is None:
            return None
        return "iarna" if self.date.month in (11, 12, 1, 2, 3, 4) else "vara"

    @property
    def track(self):
        return json.loads(self.track_json) if self.track_json else []

    @property
    def profile(self):
        return json.loads(self.profile_json) if self.profile_json else {"d": [], "e": []}

    def spark_points(self, w=160, h=36, pad=2):
        return _spark_points(self.profile, w, h, pad)


class Thought(db.Model):
    """Note libere despre munte si alte cele, nelegate de o tura anume."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    body = db.Column(db.Text, nullable=False)
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc),
        nullable=False, index=True,
    )


class Lesson(db.Model):
    """Un lucru invatat dintr-o tura: un punct scurt. Se aduna toate in /invatate."""
    id = db.Column(db.Integer, primary_key=True)
    trail_id = db.Column(db.Integer, db.ForeignKey("trail.id"), nullable=False, index=True)
    body = db.Column(db.Text, nullable=False)
    position = db.Column(db.Integer, default=0, nullable=False)
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )


class Cost(db.Model):
    """O linie de cheltuiala pentru o tura (transport, cazare, mancare...)
    sau pentru o expeditie intreaga: exact una dintre trail_id / trip_id."""
    id = db.Column(db.Integer, primary_key=True)
    trail_id = db.Column(db.Integer, db.ForeignKey("trail.id"), index=True)
    trip_id = db.Column(
        db.Integer, db.ForeignKey("trip.id", name="fk_cost_trip_id"), index=True
    )
    trip = db.relationship("Trip", back_populates="costs")
    label = db.Column(db.String(120), nullable=False)
    amount_bani = db.Column(db.Integer, nullable=False)   # suma in bani (RON * 100)
    position = db.Column(db.Integer, default=0, nullable=False)


class Checklist(db.Model):
    """Lista reutilizabila de bifat inainte de tura (ex. rucsac de o zi)."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    position = db.Column(db.Integer, default=0, nullable=False)
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )
    items = db.relationship(
        "ChecklistItem", backref="checklist", cascade="all, delete-orphan",
        lazy=True, order_by="ChecklistItem.position",
    )


class ChecklistItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    checklist_id = db.Column(
        db.Integer, db.ForeignKey("checklist.id"), nullable=False, index=True
    )
    text = db.Column(db.String(200), nullable=False)
    checked = db.Column(db.Boolean, default=False, nullable=False)
    position = db.Column(db.Integer, default=0, nullable=False)


class Photo(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    trail_id = db.Column(db.Integer, db.ForeignKey("trail.id"), nullable=False)
    key = db.Column(db.String(300), nullable=False)   # varianta display (redimensionata)
    original_key = db.Column(db.String(300))          # originalul, la rezolutie intreaga
    filename = db.Column(db.String(200))
    caption = db.Column(db.String(300))
    taken_at = db.Column(db.DateTime)                 # din EXIF, ora locala
    lat = db.Column(db.Float)                         # pozitia pe traseu
    lng = db.Column(db.Float)
    on_track = db.Column(db.Boolean, default=False)   # a putut fi plasata pe traseu?
