import secrets
from uuid import uuid4

import pytest

from app import create_app


HTTPS = "https://localhost"
PASSWORD = "correct horse battery staple"


@pytest.fixture
def client(tmp_path):
    app = create_app({
        "TESTING": True,
        "DATABASE": str(tmp_path / "test.sqlite3"),
        "JWT_SECRET": secrets.token_hex(32),
        "FORCE_HTTPS": True,
        "ENABLE_METRICS": False,
        "RATELIMIT_STORAGE_URI": "memory://",
    })
    for name in ("alice", "bob"):
        result = app.test_cli_runner().invoke(
            args=["add-user", f"{name}@example.com", name, "--password", PASSWORD]
        )
        assert result.exit_code == 0, result.output
    return app.test_client()


def login(client, name):
    response = client.post(
        "/auth/login", base_url=HTTPS, json={"email": f"{name}@example.com", "password": PASSWORD}
    )
    assert response.status_code == 200
    return response.json


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_health_and_tls_headers(client):
    for route in ("/healthz", "/livez", "/readyz"):
        assert client.get(route).status_code == 200
    response = client.get("/posts/demo", headers={"X-Forwarded-Proto": "https"})
    assert response.status_code == 301
    response = client.get("/posts/demo", base_url=HTTPS)
    assert response.status_code == 401
    assert "max-age=" in response.headers["Strict-Transport-Security"]
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "default-src 'none'" in response.headers["Content-Security-Policy"]
    assert response.headers["Cache-Control"] == "no-store"
    assert client.get("/metrics", base_url=HTTPS).status_code == 404


def test_posts_crud_and_owner_permissions(client):
    alice = bearer(login(client, "alice")["access_token"])
    bob = bearer(login(client, "bob")["access_token"])
    kwargs = {"base_url": HTTPS}

    created = client.post("/posts", json={"content": "hello", "visibility": "private"}, headers=alice, **kwargs)
    assert created.status_code == 201
    path = created.headers["Location"]
    assert client.get(path, headers=alice, **kwargs).json["content"] == "hello"
    assert client.get(path, headers=bob, **kwargs).status_code == 404
    assert client.patch(path, headers=bob, json={"content": "no"}, **kwargs).status_code == 404
    assert client.delete(path, headers=bob, **kwargs).status_code == 404
    edited = client.patch(path, headers=alice, json={"visibility": "public"}, **kwargs)
    assert edited.status_code == 200
    assert client.get(path, headers=bob, **kwargs).json["visibility"] == "public"
    assert client.delete(path, headers=alice, **kwargs).status_code == 204
    assert client.get(path, headers=alice, **kwargs).status_code == 404


@pytest.mark.parametrize("body", [
    [],
    {"content": 5, "visibility": "private"},
    {"content": "   ", "visibility": "public"},
    {"content": "ok", "visibility": "private", "author_id": "unexpected"},
    {"content": "ok", "visibility": "invalid"},
])
def test_rejects_invalid_json(client, body):
    token = login(client, "alice")["access_token"]
    response = client.post("/posts", headers=bearer(token), base_url=HTTPS, json=body)
    assert response.status_code == 400
    assert response.json["error"]["code"] == "invalid_json"


def test_restrict_body_type_and_size(client):
    token = login(client, "alice")["access_token"]
    headers = bearer(token)
    assert client.post("/posts", base_url=HTTPS, headers=headers, data="text").status_code == 415
    assert client.post("/posts", base_url=HTTPS, headers=headers, json={"content": "x" * 17000}).status_code == 413


def test_refresh_rotates_and_reuse_revokes_the_family(client):
    original = login(client, "alice")
    first_refresh = bearer(original["refresh_token"])
    post_path = f"/posts/{uuid4()}"
    assert client.get(post_path, base_url=HTTPS, headers=first_refresh).status_code == 401
    assert client.post("/auth/refresh", base_url=HTTPS, headers=bearer(original["access_token"])).status_code == 401
    rotated = client.post("/auth/refresh", base_url=HTTPS, headers=first_refresh)
    assert rotated.status_code == 200
    assert rotated.json["refresh_token"] != original["refresh_token"]
    assert client.get(post_path, base_url=HTTPS, headers=bearer(rotated.json["access_token"])).status_code == 404
    assert client.post("/auth/refresh", base_url=HTTPS, headers=first_refresh).status_code == 401
    assert client.get(post_path, base_url=HTTPS, headers=bearer(rotated.json["access_token"])).status_code == 401


def test_write_limit_is_per_authenticated_user(client):
    alice = bearer(login(client, "alice")["access_token"])
    bob = bearer(login(client, "bob")["access_token"])
    payload = {"content": "demo", "visibility": "private"}
    for _ in range(10):
        assert client.post("/posts", base_url=HTTPS, headers=alice, json=payload).status_code == 201
    blocked = client.post("/posts", base_url=HTTPS, headers=alice, json=payload)
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0
    assert client.post("/posts", base_url=HTTPS, headers=bob, json=payload).status_code == 201


def test_jwt_secret_is_required(tmp_path):
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        create_app({"JWT_SECRET": "", "DATABASE": str(tmp_path / "uninitialized.sqlite3")})
