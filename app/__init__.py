import os

from dotenv import load_dotenv
from flask import Flask, flash, redirect, render_template, url_for

from app.database import DatabaseError, DatabaseManager
from app.generator import GeminiGenerator
from app.routes import bp

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def create_app(config=None):
    """Application factory: builds and configures the Flask app."""
    load_dotenv()
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.getenv("SECRET_KEY", "dev-only-change-me"),
        DB_PATH=os.path.join(BASE_DIR, "quiz.db"),
        UPLOAD_FOLDER=os.path.join(BASE_DIR, "uploads"),
        MAX_CONTENT_LENGTH=6 * 1024 * 1024,
        GENERATOR_FACTORY=GeminiGenerator,
    )
    if config:
        app.config.update(config)

    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    app.extensions["db"] = DatabaseManager(app.config["DB_PATH"])
    app.register_blueprint(bp)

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