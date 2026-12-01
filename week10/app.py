from flask import Flask


def create_app():
    app = Flask(__name__)

    @app.get("/healthz")
    @app.get("/livez")
    def live():
        return {"status": "ok"}

    @app.get("/readyz")
    def ready():
        return {"status": "ready"}

    return app
