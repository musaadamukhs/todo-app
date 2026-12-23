import os
os.environ["SKIP_APP_INIT"] = "1"

import pytest
from app import create_app

H = {"X-Requested-With": "todo"}


@pytest.fixture()
def make_client(tmp_path):
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path}/t.db"})

    def new():
        return app.test_client()
    return new


@pytest.fixture()
def alice(make_client):
    c = make_client()
    r = c.post("/api/signup", json={"login": "alice@example.com", "password": "password123"}, headers=H)
    assert r.status_code == 201
    return c


def test_signed_out_is_redirected_and_api_blocked(make_client):
    c = make_client()
    r = c.get("/")
    assert r.status_code == 302 and r.headers["Location"].endswith("/login")
    assert c.get("/api/lists").status_code == 401
    assert c.get("/api/lists/1/items").status_code == 401


def test_signup_errors(make_client):
    c = make_client()
    assert c.post("/api/signup", json={"login": "", "password": "x"}, headers=H).get_json()["field"] == "login"
    assert c.post("/api/signup", json={"login": "bob", "password": ""}, headers=H).get_json()["field"] == "password"
    assert c.post("/api/signup", json={"login": "bob", "password": "short"}, headers=H).status_code == 400
    assert c.post("/api/signup", json={"login": "bob", "password": "longenough1"}, headers=H).status_code == 201
    r = c.post("/api/signup", json={"login": "BOB", "password": "longenough1"}, headers=H)
    assert r.status_code == 409  # duplicate, case-insensitive


def test_login_logout_and_session_persists(make_client):
    c = make_client()
    c.post("/api/signup", json={"login": "carl", "password": "password123"}, headers=H)
    c.post("/api/logout", json={}, headers=H)
    assert c.get("/api/lists").status_code == 401
    assert c.post("/api/login", json={"login": "carl", "password": "wrongwrong"}, headers=H).status_code == 401
    assert c.post("/api/login", json={"login": "", "password": ""}, headers=H).status_code == 400
    assert c.post("/api/login", json={"login": "carl", "password": "password123"}, headers=H).status_code == 200
    # a "refresh" keeps the session
    assert c.get("/").status_code == 200
    assert c.get("/api/me").get_json()["user"] == "carl"


def test_password_not_stored_plain(make_client):
    from app import User, db
    c = make_client()
    c.post("/api/signup", json={"login": "dina", "password": "password123"}, headers=H)
    with c.application.app_context():
        u = User.query.filter_by(login="dina").first()
        assert "password123" not in u.password_hash and u.password_hash.startswith(("scrypt", "pbkdf2"))


def test_csrf_header_required(alice):
    assert alice.post("/api/lists", json={"name": "x"}).status_code == 400


def test_lists_and_items_flow(alice):
    r = alice.post("/api/lists", json={"name": "  Groceries  "}, headers=H)
    assert r.status_code == 201
    lid = r.get_json()["id"]
    assert alice.post("/api/lists", json={"name": "  "}, headers=H).status_code == 400

    a = alice.post(f"/api/lists/{lid}/items", json={"text": "Rice"}, headers=H).get_json()
    b = alice.post(f"/api/lists/{lid}/items", json={"text": "Beans"}, headers=H).get_json()
    assert b["list"]["open"] == 2
    assert alice.post(f"/api/lists/{lid}/items", json={"text": ""}, headers=H).status_code == 400

    r = alice.patch(f"/api/items/{a['item']['id']}", json={"done": True}, headers=H).get_json()
    assert r["item"]["done"] and r["list"]["open"] == 1
    r = alice.patch(f"/api/items/{a['item']['id']}", json={"done": False}, headers=H).get_json()
    assert not r["item"]["done"] and r["list"]["open"] == 2
    r = alice.patch(f"/api/items/{a['item']['id']}", json={"text": "Brown rice"}, headers=H).get_json()
    assert r["item"]["text"] == "Brown rice"
    assert alice.patch(f"/api/items/{a['item']['id']}", json={"text": " "}, headers=H).status_code == 400

    alice.patch(f"/api/items/{b['item']['id']}", json={"done": True}, headers=H)
    r = alice.delete(f"/api/lists/{lid}/completed", headers=H).get_json()
    assert r["list"]["total"] == 1

    assert alice.patch(f"/api/lists/{lid}", json={"name": "Market"}, headers=H).get_json()["name"] == "Market"
    r = alice.delete(f"/api/items/{a['item']['id']}", headers=H).get_json()
    assert r["list"]["total"] == 0
    assert alice.delete(f"/api/lists/{lid}", headers=H).status_code == 200
    assert alice.get("/api/lists").get_json()["lists"] == []


def test_users_cannot_touch_each_others_data(make_client):
    a, b = make_client(), make_client()
    a.post("/api/signup", json={"login": "anna", "password": "password123"}, headers=H)
    b.post("/api/signup", json={"login": "ben", "password": "password123"}, headers=H)
    lid = a.post("/api/lists", json={"name": "Private"}, headers=H).get_json()["id"]
    iid = a.post(f"/api/lists/{lid}/items", json={"text": "secret"}, headers=H).get_json()["item"]["id"]

    assert b.get("/api/lists").get_json()["lists"] == []
    assert b.get(f"/api/lists/{lid}/items").status_code == 404
    assert b.post(f"/api/lists/{lid}/items", json={"text": "hack"}, headers=H).status_code == 404
    assert b.patch(f"/api/lists/{lid}", json={"name": "mine"}, headers=H).status_code == 404
    assert b.delete(f"/api/lists/{lid}", headers=H).status_code == 404
    assert b.patch(f"/api/items/{iid}", json={"done": True}, headers=H).status_code == 404
    assert b.delete(f"/api/items/{iid}", headers=H).status_code == 404
    assert b.delete(f"/api/lists/{lid}/completed", headers=H).status_code == 404
    # still intact for the owner
    assert a.get(f"/api/lists/{lid}/items").get_json()["items"][0]["text"] == "secret"


def test_same_data_from_another_device(make_client):
    a = make_client()
    a.post("/api/signup", json={"login": "eve", "password": "password123"}, headers=H)
    a.post("/api/lists", json={"name": "Shared across devices"}, headers=H)
    phone = make_client()
    phone.post("/api/login", json={"login": "eve", "password": "password123"}, headers=H)
    assert phone.get("/api/lists").get_json()["lists"][0]["name"] == "Shared across devices"


def test_html_is_escaped_in_json_not_rendered(alice):
    lid = alice.post("/api/lists", json={"name": "<script>alert(1)</script>"}, headers=H).get_json()["id"]
    assert alice.get("/api/lists").get_json()["lists"][0]["name"] == "<script>alert(1)</script>"
    r = alice.get("/")
    assert "<script>alert(1)" not in r.get_data(as_text=True)


def test_security_headers(make_client):
    r = make_client().get("/login")
    assert "default-src 'self'" in r.headers["Content-Security-Policy"]
    assert r.headers["X-Content-Type-Options"] == "nosniff"
