from flask import Flask, jsonify

from config import Config
from extensions import db
from routes.payments import payments_bp
from routes.webhooks import webhooks_bp


def create_app() -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)

    db.init_app(app)

    app.register_blueprint(payments_bp)
    app.register_blueprint(webhooks_bp)


    with app.app_context():
        db.create_all()

    return app


app = create_app()
