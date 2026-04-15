"""Flask application factory and extension/bootstrap wiring."""

import os
from flask import Flask
from flask_session import Session
from config import Config


def create_app(config_class=Config):
    """
    Application factory function.
    Creates and configures the Flask application instance.

    Args:
        config_class: Configuration class to use (default: Config)

    Returns:
        Fully configured Flask application instance
    """

    base_dir = os.path.dirname(os.path.dirname(__file__))
    app = Flask(
        __name__,
        template_folder=os.path.join(base_dir, 'templates'),
        static_folder=os.path.join(base_dir, 'static')
    )

    app.config.from_object(config_class)

    config_class.validate()

    from app.models import db, init_db
    db.init_app(app)

    db_uri = app.config.get('SQLALCHEMY_DATABASE_URI', '')
    if db_uri.startswith('sqlite:///'):
        db_path = db_uri.replace('sqlite:///', '')
        db_dir = os.path.dirname(db_path)
        if db_dir and not os.path.exists(db_dir):
            os.makedirs(db_dir, exist_ok=True)

    with app.app_context():
        init_db(app)

    session_dir = app.config.get('SESSION_FILE_DIR', os.path.join(base_dir, 'flask_session'))
    if not os.path.exists(session_dir):
        os.makedirs(session_dir, exist_ok=True)
    Session(app)

    try:
        from flask_limiter import Limiter
        from flask_limiter.util import get_remote_address

        limiter = Limiter(
            app=app,
            key_func=get_remote_address,
            default_limits=["200 per day", "50 per hour"],
            storage_uri="memory://"
        )
        app.limiter = limiter
    except ImportError:
        print("  ⚠  flask-limiter not installed. Rate limiting is disabled.")
        app.limiter = None

    from app.auth import init_oauth
    init_oauth(app)

    from app.auth import auth_bp
    app.register_blueprint(auth_bp)

    from app.routes import main_bp
    app.register_blueprint(main_bp)

    @app.after_request
    def add_security_headers(response):
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['X-XSS-Protection'] = '1; mode=block'
        return response

    from datetime import timedelta
    app.permanent_session_lifetime = timedelta(days=7)

    if app.debug:
        print("\n  Registered Routes:")
        for rule in sorted(app.url_map.iter_rules(), key=lambda r: r.rule):
            methods = ','.join(sorted(rule.methods - {'HEAD', 'OPTIONS'}))
            print(f"    {rule.rule:<40s} [{methods}]")
        print()

    return app
