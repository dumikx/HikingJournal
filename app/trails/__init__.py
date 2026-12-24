from flask import Blueprint

bp = Blueprint("trails", __name__)

from . import routes  # noqa: E402,F401
from . import trips  # noqa: E402,F401
from . import journal  # noqa: E402,F401
