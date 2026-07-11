from datetime import timedelta

from flask import (abort, current_app, flash, redirect, render_template,
                   request, url_for)
from flask_login import current_user, login_required

from ..extensions import db
from ..models import Thought
from . import bp


def _local(dt):
    """created_at e in UTC; afisam in ora Romaniei (offsetul din config)."""
    return dt + timedelta(hours=current_app.config["PHOTO_TZ_OFFSET_HOURS"])


@bp.route("/note")
@login_required
def index():
    thoughts = (Thought.query.filter_by(user_id=current_user.id)
                .order_by(Thought.created_at.desc()).all())
    return render_template("thoughts.html", thoughts=thoughts, local=_local)


@bp.route("/ganduri")
@login_required
def index_old():
    """Adresa veche a sectiunii, pastrata ca redirect."""
    return redirect(url_for("thoughts.index"))


@bp.route("/note", methods=["POST"])
@login_required
def create():
    body = (request.form.get("body") or "").strip()
    if not body:
        flash("Nota e goală — scrie ceva întâi.")
        return redirect(url_for("thoughts.index"))
    db.session.add(Thought(user_id=current_user.id, body=body))
    db.session.commit()
    return redirect(url_for("thoughts.index"))


@bp.route("/note/<int:thought_id>/delete", methods=["POST"])
@login_required
def delete(thought_id):
    t = db.get_or_404(Thought, thought_id)
    if t.user_id != current_user.id:
        abort(404)
    db.session.delete(t)
    db.session.commit()
    return redirect(url_for("thoughts.index"))
