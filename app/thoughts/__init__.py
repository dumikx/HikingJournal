from flask import Blueprint

bp = Blueprint("thoughts", __name__)

from . import routes  # noqa: E402,F401
