import os
from datetime import timedelta

from dotenv import load_dotenv
from flask import Flask, flash, redirect, render_template, request, session, url_for
from werkzeug.middleware.proxy_fix import ProxyFix

from app.database import DatabaseError, DatabaseManager
from app.generator import GeminiGenerator
from app.limits import GenerationLimits
from app.routes import bp

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _int_env(name, default):
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


def create_app(config=None):
    """Application factory: builds and configures the Flask app."""
    load_dotenv()
    app = Flask(__name__)
    on_render = bool(os.getenv("RENDER"))
    app.config.update(
        SECRET_KEY=os.getenv("SECRET_KEY", "dev-only-change-me"),
        DB_PATH=os.path.join(BASE_DIR, "quiz.db"),
        UPLOAD_FOLDER=os.path.join(BASE_DIR, "uploads"),
        MAX_CONTENT_LENGTH=6 * 1024 * 1024,
        GENERATOR_FACTORY=GeminiGenerator,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=on_render,
        PERMANENT_SESSION_LIFETIME=timedelta(days=365),
        LIMIT_WORKSPACE_PER_HOUR=_int_env("LIMIT_WORKSPACE_PER_HOUR", 10),
        LIMIT_IP_PER_HOUR=_int_env("LIMIT_IP_PER_HOUR", 30),
        LIMIT_GLOBAL_PER_DAY=_int_env("LIMIT_GLOBAL_PER_DAY", 300),
    )
    if config:
        app.config.update(config)
    if on_render:  # behind Render's proxy: trust its forwarded address and scheme
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    app.extensions["db"] = DatabaseManager(app.config["DB_PATH"])
    app.extensions["limits"] = GenerationLimits(
        app.config["LIMIT_WORKSPACE_PER_HOUR"], app.config["LIMIT_IP_PER_HOUR"],
        app.config["LIMIT_GLOBAL_PER_DAY"])
    app.register_blueprint(bp)

    @app.before_request
    def ensure_workspace():
        """Every browser gets a private workspace (no login needed)."""
        if request.endpoint == "static":
            return
        if "wid" not in session:
            import uuid
            session["wid"] = uuid.uuid4().hex
        session.permanent = True

    @app.errorhandler(404)
    def not_found(error):
        return render_template("error.html", code=404,
                               message="That page could not be found."), 404

    @app.errorhandler(413)
    def too_large(error):
        flash("File is too large. Maximum size is 5 MB.", "danger")
        return redirect(url_for("main.index"))

    @app.errorhandler(DatabaseError)
    def database_error(error):
        return render_template("error.html", code=500, message=str(error)), 500

    return app