from flask import Flask

from .config import AppConfig
from .db import ensure_directories, init_db
from .routes import bp as main_bp
from .security import check_basic_auth


def create_app() -> Flask:
    config = AppConfig.load()
    ensure_directories(config)
    init_db(config)

    app = Flask(__name__)
    app.config["SECRET_KEY"] = config.secret_key
    app.config["APP_CONFIG"] = config

    @app.before_request
    def require_basic_auth():
        return check_basic_auth(config)

    app.register_blueprint(main_bp)
    return app
