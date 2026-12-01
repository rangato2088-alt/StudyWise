
from flask import Flask, render_template

from sqlalchemy import text

from config import Config

from app.extensions import db, limiter, csrf
from app.asset_cache import configure_asset_cache

from app.routes.auth import auth_bp
from app.routes.onboarding import onboarding_bp
from app.routes.planning import planning_bp
from app.routes.availability import availability_bp
from app.routes.subjects import subjects_bp
from app.routes.tasks import tasks_bp
from app.routes.dependencies import dependencies_bp
from app.routes.schedules import schedules_bp
from app.routes.dashboard import dashboard_bp
from app.routes.study_timer import study_timer_bp
from app.routes.study_progress import study_progress_bp
from app.routes.study_history import study_history_bp
from app.routes.what_if import what_if_bp
from app.routes.recommendations import recommendations_bp
from app.routes.billing import billing_bp

import app.database_timezone


def create_app():

    app = Flask(__name__)

    app.config.from_object(Config)
    configure_asset_cache(app)

    db.init_app(app)
    limiter.init_app(app)
    csrf.init_app(app)

    app.register_blueprint(auth_bp)
    app.register_blueprint(onboarding_bp)
    app.register_blueprint(planning_bp)
    app.register_blueprint(availability_bp)
    app.register_blueprint(subjects_bp)
    app.register_blueprint(tasks_bp)
    app.register_blueprint(dependencies_bp)
    app.register_blueprint(schedules_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(study_timer_bp)
    app.register_blueprint(study_progress_bp)
    app.register_blueprint(study_history_bp)
    app.register_blueprint(what_if_bp)
    app.register_blueprint(recommendations_bp)
    app.register_blueprint(billing_bp)


    @app.get("/")
    def home():

        return render_template("start.html")


    @app.get("/health")
    def health():

        try:

            db.session.execute(text("SELECT 1"))

            return {
                "status": "ok",
                "database": "connected"
            }, 200

        except Exception:

            db.session.rollback()

            return {
                "status": "error",
                "database": "disconnected"
            }, 503


    @app.get("/preview")
    def preview():

        return render_template("register.html")


    @app.get("/preview/verify-email")
    def preview_verify_email():

        return render_template(
            "verify_email.html",
            email="student@example.com",
            resend_remaining=0
        )


    @app.get("/preview/login")
    def preview_login():

        return render_template("login.html")


    return app
