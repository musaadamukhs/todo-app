"""Simple to-do list web app with user accounts (Flask + SQLAlchemy).

Runs on SQLite locally and on PostgreSQL in production (set DATABASE_URL).
"""
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone

from flask import Flask, jsonify, redirect, render_template, request, session
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import func
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

PRODUCTION = os.getenv("APP_ENV", "development").lower() == "production"


def _db_url():
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        return "sqlite:///" + os.path.join(os.path.dirname(os.path.abspath(__file__)), "todo.db")
    # Render/Heroku style URLs -> the psycopg 3 driver
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def _secret():
    key = os.getenv("SECRET_KEY", "").strip()
    if key:
        return key
    if PRODUCTION:
        raise RuntimeError("SECRET_KEY must be set when APP_ENV=production")
    return "dev-only-" + secrets.token_hex(16)  # sessions reset on restart; fine for local use


db = SQLAlchemy()


def now():
    return datetime.now(timezone.utc)


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    login = db.Column(db.String(80), unique=True, nullable=False, index=True)  # lower-cased
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=now)


class TodoList(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    name = db.Column(db.String(100), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=now)
    items = db.relationship("Item", backref="list", cascade="all, delete-orphan")


class Item(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    list_id = db.Column(db.Integer, db.ForeignKey("todo_list.id"), nullable=False, index=True)
    text = db.Column(db.String(300), nullable=False)
    done = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime(timezone=True), default=now)


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=_secret(),
        SQLALCHEMY_DATABASE_URI=_db_url(),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=PRODUCTION,
        PERMANENT_SESSION_LIFETIME=timedelta(days=7),
        MAX_CONTENT_LENGTH=64 * 1024,
    )
    if test_config:
        app.config.update(test_config)
    if PRODUCTION:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    db.init_app(app)
    with app.app_context():
        db.create_all()

    attempts = {}  # (ip, login) -> [timestamps]; simple brute-force brake

    # ---------- helpers ----------
    def err(message, status=400, field=None):
        body = {"error": message}
        if field:
            body["field"] = field
        return jsonify(body), status

    def current_user():
        uid = session.get("uid")
        return db.session.get(User, uid) if uid else None

    def own_list(list_id):
        u = current_user()
        if not u:
            return None
        return TodoList.query.filter_by(id=list_id, user_id=u.id).first()

    def own_item(item_id):
        u = current_user()
        if not u:
            return None
        return (Item.query.join(TodoList, Item.list_id == TodoList.id)
                .filter(Item.id == item_id, TodoList.user_id == u.id).first())

    def clean(value, limit):
        return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]

    def list_json(lst):
        open_n = Item.query.filter_by(list_id=lst.id, done=False).count()
        total = Item.query.filter_by(list_id=lst.id).count()
        return {"id": lst.id, "name": lst.name, "open": open_n, "total": total}

    def item_json(it):
        return {"id": it.id, "text": it.text, "done": it.done}

    # ---------- security headers, CSRF, HTTPS ----------
    @app.before_request
    def guard():
        if PRODUCTION and request.headers.get("X-Forwarded-Proto", "https") == "http":
            return redirect(request.url.replace("http://", "https://", 1), code=301)
        if request.path.startswith("/api/") and request.method not in ("GET", "HEAD", "OPTIONS"):
            # A cross-site form cannot set this header, so this blocks CSRF.
            if request.headers.get("X-Requested-With") != "todo":
                return err("Bad request.", 400)
        if request.path.startswith("/api/") and request.path not in ("/api/login", "/api/signup"):
            if request.path != "/api/me" and not current_user():
                return err("Please sign in.", 401)

    @app.after_request
    def headers(resp):
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; "
            "base-uri 'none'; form-action 'self'")
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "same-origin"
        if PRODUCTION:
            resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        if request.path.startswith("/api/") or request.path in ("/", "/login"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    # ---------- pages ----------
    @app.get("/")
    def home():
        if not current_user():
            return redirect("/login")
        return render_template("app.html")

    @app.get("/login")
    def login_page():
        if current_user():
            return redirect("/")
        return render_template("auth.html")

    @app.get("/healthz")
    def healthz():
        return "ok"

    # ---------- auth ----------
    @app.get("/api/me")
    def me():
        u = current_user()
        return jsonify({"user": u.login if u else None})

    def read_credentials():
        data = request.get_json(silent=True) or {}
        return clean(data.get("login"), 80).lower(), str(data.get("password") or "")

    @app.post("/api/signup")
    def signup():
        login, password = read_credentials()
        if not login:
            return err("Enter an email or username.", field="login")
        if len(login) < 3:
            return err("Email or username must be at least 3 characters.", field="login")
        if not password:
            return err("Enter a password.", field="password")
        if len(password) < 8:
            return err("Password must be at least 8 characters.", field="password")
        if len(password) > 200:
            return err("Password is too long.", field="password")
        if User.query.filter(func.lower(User.login) == login).first():
            return err("An account with that email or username already exists.", 409, "login")
        u = User(login=login, password_hash=generate_password_hash(password))
        db.session.add(u)
        db.session.commit()
        session.clear()
        session.permanent = True
        session["uid"] = u.id
        return jsonify({"user": u.login}), 201

    @app.post("/api/login")
    def login():
        login, password = read_credentials()
        if not login:
            return err("Enter your email or username.", field="login")
        if not password:
            return err("Enter your password.", field="password")
        key = (request.remote_addr, login)
        t = time.time()
        recent = [x for x in attempts.get(key, []) if t - x < 300]
        if len(recent) >= 8:
            return err("Too many attempts. Wait a few minutes and try again.", 429)
        u = User.query.filter_by(login=login).first()
        if not u or not check_password_hash(u.password_hash, password):
            recent.append(t)
            attempts[key] = recent
            return err("Wrong email/username or password.", 401)
        attempts.pop(key, None)
        session.clear()
        session.permanent = True
        session["uid"] = u.id
        return jsonify({"user": u.login})

    @app.post("/api/logout")
    def logout():
        session.clear()
        return jsonify({"ok": True})

    # ---------- lists ----------
    @app.get("/api/lists")
    def lists_get():
        u = current_user()
        rows = TodoList.query.filter_by(user_id=u.id).order_by(TodoList.id).all()
        return jsonify({"lists": [list_json(r) for r in rows]})

    @app.post("/api/lists")
    def lists_add():
        name = clean((request.get_json(silent=True) or {}).get("name"), 100)
        if not name:
            return err("Give the list a name.", field="name")
        lst = TodoList(user_id=current_user().id, name=name)
        db.session.add(lst)
        db.session.commit()
        return jsonify(list_json(lst)), 201

    @app.patch("/api/lists/<int:list_id>")
    def lists_rename(list_id):
        lst = own_list(list_id)
        if not lst:
            return err("List not found.", 404)
        name = clean((request.get_json(silent=True) or {}).get("name"), 100)
        if not name:
            return err("Give the list a name.", field="name")
        lst.name = name
        db.session.commit()
        return jsonify(list_json(lst))

    @app.delete("/api/lists/<int:list_id>")
    def lists_delete(list_id):
        lst = own_list(list_id)
        if not lst:
            return err("List not found.", 404)
        db.session.delete(lst)
        db.session.commit()
        return jsonify({"ok": True})

    # ---------- items ----------
    @app.get("/api/lists/<int:list_id>/items")
    def items_get(list_id):
        lst = own_list(list_id)
        if not lst:
            return err("List not found.", 404)
        rows = Item.query.filter_by(list_id=lst.id).order_by(Item.id).all()
        return jsonify({"list": list_json(lst), "items": [item_json(r) for r in rows]})

    @app.post("/api/lists/<int:list_id>/items")
    def items_add(list_id):
        lst = own_list(list_id)
        if not lst:
            return err("List not found.", 404)
        text = clean((request.get_json(silent=True) or {}).get("text"), 300)
        if not text:
            return err("Type something to add.", field="text")
        it = Item(list_id=lst.id, text=text)
        db.session.add(it)
        db.session.commit()
        return jsonify({"item": item_json(it), "list": list_json(lst)}), 201

    @app.patch("/api/items/<int:item_id>")
    def items_update(item_id):
        it = own_item(item_id)
        if not it:
            return err("Item not found.", 404)
        data = request.get_json(silent=True) or {}
        if "text" in data:
            text = clean(data["text"], 300)
            if not text:
                return err("An item cannot be empty.", field="text")
            it.text = text
        if "done" in data:
            if not isinstance(data["done"], bool):
                return err("Invalid value.", 400)
            it.done = data["done"]
        db.session.commit()
        return jsonify({"item": item_json(it), "list": list_json(it.list)})

    @app.delete("/api/items/<int:item_id>")
    def items_delete(item_id):
        it = own_item(item_id)
        if not it:
            return err("Item not found.", 404)
        lst = it.list
        db.session.delete(it)
        db.session.commit()
        return jsonify({"list": list_json(lst)})

    @app.delete("/api/lists/<int:list_id>/completed")
    def items_clear_done(list_id):
        lst = own_list(list_id)
        if not lst:
            return err("List not found.", 404)
        Item.query.filter_by(list_id=lst.id, done=True).delete()
        db.session.commit()
        return jsonify({"list": list_json(lst)})

    return app


app = create_app() if os.getenv("SKIP_APP_INIT") != "1" else None

if __name__ == "__main__":
        app.run(port=int(os.getenv("PORT", "5077")), debug=not PRODUCTION, use_reloader=False)