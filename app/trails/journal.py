"""Gandurile turei si lucrurile invatate, editate direct din pagina (JSON)."""
import re

from flask import abort, get_template_attribute, jsonify, render_template, request
from flask_login import current_user, login_required

from ..extensions import db
from ..models import Lesson, Trail
from . import bp
from .routes import _own_trail
from .trips import own_trip

MAX_LESSON = 1000


def _text(field):
    data = request.get_json(silent=True)
    value = data.get(field) if isinstance(data, dict) else None
    if not isinstance(value, str):
        abort(400)
    return value.replace("\r\n", "\n").strip()


def _save_notes(obj):
    obj.notes = _text("notes") or None
    db.session.commit()
    return jsonify(notes=obj.notes or "")


@bp.route("/trail/<int:trail_id>/notes", methods=["POST"])
@login_required
def save_notes(trail_id):
    return _save_notes(_own_trail(trail_id))


@bp.route("/trip/<int:trip_id>/notes", methods=["POST"])
@login_required
def trip_save_notes(trip_id):
    return _save_notes(own_trip(trip_id))


def split_points(text):
    """Un rand = un punct. Scoate liniutele / bulinele / numerotarea din listele lipite."""
    lines = (re.sub(r"^\s*(?:[-*•–—]|\d{1,2}[.)])\s+", "", ln).strip()
             for ln in text.split("\n"))
    return [ln[:MAX_LESSON] for ln in lines if ln]


@bp.route("/trail/<int:trail_id>/lessons", methods=["POST"])
@login_required
def lesson_add(trail_id):
    trail = _own_trail(trail_id)
    points = split_points(_text("body"))
    if not points:
        return jsonify(error="Scrie cel puțin un punct."), 400
    last = max((x.position for x in trail.lessons), default=0)
    new = [Lesson(trail_id=trail.id, body=p, position=last + i)
           for i, p in enumerate(points, 1)]
    db.session.add_all(new)
    db.session.commit()
    row = get_template_attribute("_journal.html", "lesson_row")
    return jsonify(html="".join(row(x) for x in new))


@bp.route("/lesson/<int:lesson_id>", methods=["POST"])
@login_required
def lesson_edit(lesson_id):
    """Salveaza textul punctului; text gol = sterge punctul."""
    lesson = db.session.get(Lesson, lesson_id)
    if lesson is None or lesson.trail.user_id != current_user.id:
        abort(404)
    body = " ".join(_text("body").split())[:MAX_LESSON]
    if body:
        lesson.body = body
    else:
        db.session.delete(lesson)
    db.session.commit()
    return jsonify(body=body)


@bp.route("/invatate")
@login_required
def lessons():
    """Toate lucrurile invatate, grupate pe ture, cele mai noi primele."""
    groups = (Trail.query.filter_by(user_id=current_user.id)
              .filter(Trail.lessons.any())
              .order_by(Trail.date.desc(), Trail.id.desc()).all())
    return render_template("lessons.html", groups=groups,
                           total=sum(len(t.lessons) for t in groups))
