"""The login gate in demo/auth.py, through the real app. No Neo4j needed: only routes that read files are called."""
import bcrypt
import pytest
from fastapi.testclient import TestClient

from demo import app as app_mod
from demo import auth

PASSWORD = "sleep-hrv-demo"
# Caddy's `hash-password` writes $2a$; the bcrypt package writes $2b$. Accept both, as the VM's hash is Caddy's.
CADDY_STYLE_HASH = "$2a" + bcrypt.hashpw(PASSWORD.encode(), bcrypt.gensalt(rounds=4)).decode()[3:]


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(app_mod.synth_data, "RUNTIME", tmp_path)
    monkeypatch.setenv("DEMO_PASSWORD_HASH", CADDY_STYLE_HASH)
    monkeypatch.setenv("DEMO_SESSION_SECRET", "test-secret")
    auth._failures.clear()
    return TestClient(app_mod.app, follow_redirects=False)


def test_without_a_hash_nothing_is_gated(monkeypatch, tmp_path):
    monkeypatch.setattr(app_mod.synth_data, "RUNTIME", tmp_path)
    monkeypatch.delenv("DEMO_PASSWORD_HASH", raising=False)
    c = TestClient(app_mod.app, follow_redirects=False)
    assert c.get("/").status_code == 200
    assert c.get("/api/personas").status_code == 200
    assert c.get("/login").status_code == 303  # no login page when there is nothing to log in to


def test_signed_out_pages_redirect_and_api_calls_get_401(client):
    assert client.get("/").headers["location"] == "/login"
    assert client.get("/?persona=P2").headers["location"] == "/login?next=/%3Fpersona%3DP2"
    r = client.get("/api/personas")
    assert r.status_code == 401 and r.json() == {"detail": "login required"}
    assert client.post("/api/ask", json={"persona": "P1", "question": "x"}).status_code == 401
    # The container healthcheck needs no login (500 rather than 200 when Neo4j is down; either way not 401).
    assert TestClient(app_mod.app, raise_server_exceptions=False).get("/api/health").status_code != 401
    page = client.get("/login")
    assert page.status_code == 200 and "访问密码" in page.text


def test_wrong_password_is_refused_without_a_cookie(client):
    r = client.post("/api/login", json={"password": "nope"})
    assert r.status_code == 401 and auth.COOKIE not in r.cookies


def test_right_password_opens_the_app_and_logout_closes_it(client):
    r = client.post("/api/login", json={"password": PASSWORD}, headers={"x-forwarded-proto": "https"})
    assert r.status_code == 204
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "Secure" in cookie and "SameSite=lax" in cookie
    client.cookies.set(auth.COOKIE, r.cookies[auth.COOKIE])
    assert client.get("/").status_code == 200
    assert client.get("/api/personas").status_code == 200
    assert client.get("/login").headers["location"] == "/"  # already signed in
    client.post("/api/logout")
    client.cookies.clear()
    assert client.get("/api/personas").status_code == 401


def test_cookie_is_not_secure_over_plain_http(client):
    r = client.post("/api/login", json={"password": PASSWORD})
    assert r.status_code == 204 and "Secure" not in r.headers["set-cookie"]


def test_expired_or_forged_tokens_are_rejected(client):
    assert auth.valid(auth.make_token())
    assert not auth.valid(auth.make_token(now=0))  # expired in 1970
    expires = auth.make_token().split(".")[0]
    assert not auth.valid(f"{expires}.{'0' * 64}")
    assert not auth.valid("garbage") and not auth.valid(None)
    client.cookies.set(auth.COOKIE, f"{expires}.{'0' * 64}")
    assert client.get("/api/personas").status_code == 401


def test_repeated_failures_from_one_client_are_throttled(client):
    attacker = {"x-forwarded-for": "198.51.100.7"}
    for _ in range(auth.FAILURES_ALLOWED):
        assert client.post("/api/login", json={"password": "nope"}, headers=attacker).status_code == 401
    r = client.post("/api/login", json={"password": PASSWORD}, headers=attacker)
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0
    # Only the last X-Forwarded-For entry counts (Caddy appends it), so a forged first entry does not help...
    forged = {"x-forwarded-for": "203.0.113.9, 198.51.100.7"}
    assert client.post("/api/login", json={"password": PASSWORD}, headers=forged).status_code == 429
    # ...and other visitors are unaffected.
    assert client.post("/api/login", json={"password": PASSWORD},
                       headers={"x-forwarded-for": "198.51.100.8"}).status_code == 204
