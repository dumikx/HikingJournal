from flask import abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from ..extensions import db
from ..models import Checklist, ChecklistItem
from . import bp


def _own_list(list_id):
    cl = db.session.get(Checklist, list_id)
    if cl is None or cl.user_id != current_user.id:
        abort(404)
    return cl


def _own_item(item_id):
    it = db.session.get(ChecklistItem, item_id)
    if it is None or it.checklist.user_id != current_user.id:
        abort(404)
    return it


@bp.route("/liste")
@login_required
def index():
    lists = (Checklist.query.filter_by(user_id=current_user.id)
             .order_by(Checklist.position, Checklist.id).all())
    return render_template("checklists.html", lists=lists)


@bp.route("/liste", methods=["POST"])
@login_required
def create_list():
    name = (request.form.get("name") or "").strip()
    if not name:
        flash("Dă un nume listei — ex. „Tură de o zi”.")
        return redirect(url_for("checklists.index"))
    last = (db.session.query(db.func.max(Checklist.position))
            .filter_by(user_id=current_user.id).scalar())
    db.session.add(Checklist(user_id=current_user.id, name=name[:120],
                             position=(last or 0) + 1))
    db.session.commit()
    return redirect(url_for("checklists.index"))


@bp.route("/liste/<int:list_id>/delete", methods=["POST"])
@login_required
def delete_list(list_id):
    db.session.delete(_own_list(list_id))
    db.session.commit()
    return redirect(url_for("checklists.index"))


@bp.route("/liste/<int:list_id>/items", methods=["POST"])
@login_required
def add_item(list_id):
    cl = _own_list(list_id)
    text = (request.form.get("text") or "").strip()
    if text:
        last = max((i.position for i in cl.items), default=0)
        db.session.add(ChecklistItem(checklist_id=cl.id, text=text[:200],
                                     position=last + 1))
        db.session.commit()
    return redirect(url_for("checklists.index"))


@bp.route("/liste/items/<int:item_id>/toggle", methods=["POST"])
@login_required
def toggle_item(item_id):
    it = _own_item(item_id)
    it.checked = not it.checked
    db.session.commit()
    return jsonify(checked=it.checked)


@bp.route("/liste/items/<int:item_id>/delete", methods=["POST"])
@login_required
def delete_item(item_id):
    it = _own_item(item_id)
    db.session.delete(it)
    db.session.commit()
    return redirect(url_for("checklists.index"))


@bp.route("/liste/<int:list_id>/reset", methods=["POST"])
@login_required
def reset_list(list_id):
    cl = _own_list(list_id)
    for it in cl.items:
        it.checked = False
    db.session.commit()
    return redirect(url_for("checklists.index"))
