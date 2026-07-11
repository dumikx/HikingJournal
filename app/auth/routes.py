import re

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from ..extensions import db
from ..models import User
from . import bp

_USERNAME = re.compile(r"^[a-zA-Z0-9._-]{3,32}$")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("trails.index"))
    if request.method == "POST":
        user = User.query.filter_by(username=request.form.get("username", "").strip()).first()
        if user and user.check_password(request.form.get("password", "")):
            login_user(user, remember=True)
            return redirect(request.args.get("next") or url_for("trails.index"))
        flash("User sau parola gresite.")
    return render_template("login.html")


@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("trails.index"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")
        if not _USERNAME.match(username):
            flash("Userul trebuie să aibă 3–32 de caractere: litere, cifre, . _ -")
        elif len(password) < 8:
            flash("Parola trebuie să aibă cel puțin 8 caractere.")
        elif password != confirm:
            flash("Parolele nu se potrivesc.")
        elif User.query.filter(db.func.lower(User.username) == username.lower()).first():
            flash("Userul există deja — alege altul.")
        else:
            user = User(username=username)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            login_user(user, remember=True)
            flash("Bun venit! Contul tău e gata — adaugă prima tură.")
            return redirect(url_for("trails.index"))
    return render_template("register.html")


@bp.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("auth.login"))
