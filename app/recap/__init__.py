from flask import Blueprint

bp = Blueprint("recap", __name__)

from . import routes  # noqa: E402,F401
