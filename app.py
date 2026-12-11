
import os
import re
import json
import smtplib
import ssl
import random
import string
import secrets
from datetime import datetime, timedelta
from email.message import EmailMessage

import requests
from authlib.integrations.flask_client import OAuth
from flask import Flask, render_template, request, jsonify, session, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager, UserMixin, login_user, logout_user,
    login_required, current_user
)
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)

app.config["SECRET_KEY"] = os.environ.get(
    "SECRET_KEY", "change-this-secret-before-deploying"
)

db_url = os.environ.get("DATABASE_URL", "sqlite:///kawi.db")

if db_url.startswith("postgres://"):
    db_url = db_url.replace("postgres://", "postgresql+psycopg://", 1)
elif db_url.startswith("postgresql://"):
    db_url = db_url.replace("postgresql://", "postgresql+psycopg://", 1)

app.config["SQLALCHEMY_DATABASE_URI"] = db_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = (
    os.environ.get("COOKIE_SECURE", "true").lower() == "true"
)
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=30)

db = SQLAlchemy(app)

login_manager = LoginManager(app)
login_manager.login_view = "home"

oauth = OAuth(app)

if os.environ.get("GOOGLE_CLIENT_ID") and os.environ.get("GOOGLE_CLIENT_SECRET"):
    oauth.register(
        name="google",
        client_id=os.environ["GOOGLE_CLIENT_ID"],
        client_secret=os.environ["GOOGLE_CLIENT_SECRET"],
        server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
        client_kwargs={"scope": "openid email profile"},
    )


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    username = db.Column(db.String(40), unique=True, nullable=False, index=True)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255))
    google_sub = db.Column(db.String(255), unique=True)
    verified = db.Column(db.Boolean, default=False, nullable=False)
    dashboard = db.Column(db.Text, default="{}", nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Verification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), nullable=False, index=True)
    code_hash = db.Column(db.String(255), nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


def make_username(name):
    stem = re.sub(r"[^a-z0-9]", "", name.lower())[:18] or "kawiuser"
    candidate = stem

    while User.query.filter_by(username=candidate).first():
        candidate = stem[:14] + "".join(
            random.choices(string.digits, k=4)
        )

    return candidate


def send_verification(email, code):
    host = os.environ.get("SMTP_HOST")
    user = os.environ.get("SMTP_USERNAME")
    password = os.environ.get("SMTP_PASSWORD")
    sender = os.environ.get("SMTP_FROM", user or "")

    if not all([host, user, password, sender]):
        raise RuntimeError(
            "Email delivery is not configured. Check SMTP settings in Render."
        )

    msg = EmailMessage()
    msg["Subject"] = "Your KAWI verification code"
    msg["From"] = sender
    msg["To"] = email

    msg.set_content(
        f"Your KAWI verification code is {code}. "
        "It expires in 10 minutes. If you did not request this, ignore this email."
    )

    port = int(os.environ.get("SMTP_PORT", "587"))

    if port == 465:
        with smtplib.SMTP_SSL(
            host, port, context=ssl.create_default_context()
        ) as server:
            server.login(user, password)
            server.send_message(msg)
    else:
        with smtplib.SMTP(host, port) as server:
            server.starttls(context=ssl.create_default_context())
            server.login(user, password)
            server.send_message(msg)


def clean_dashboard(raw):
    if not isinstance(raw, dict):
        raw = {}

    allowed_themes = {
        "violet", "blue", "pink", "green", "dark", "sunset"
    }

    theme = raw.get("theme", "violet")
    if theme not in allowed_themes:
        theme = "violet"

    widgets = []

    for item in raw.get("widgets", [])[:16]:
        if not isinstance(item, dict):
            continue

        kind = item.get("type", "text")
        if kind not in {"text", "stat", "link", "menu", "image"}:
            kind = "text"

        widget = {
            "type": kind,
            "title": str(item.get("title", "Untitled"))[:80],
            "content": str(item.get("content", ""))[:500]
        }

        if kind == "link":
            url = str(item.get("url", ""))[:500]
            if url.startswith(("https://", "http://")):
                widget["url"] = url

        if kind == "stat":
            widget["value"] = str(item.get("value", ""))[:40]

        widgets.append(widget)

    menu = raw.get("menu", [])
    if not isinstance(menu, list):
        menu = []

    return {
        "configured": bool(raw.get("configured", False)),
        "title": str(raw.get("title", "My dashboard"))[:80],
        "theme": theme,
        "menu": [
            str(item)[:40]
            for item in menu[:8]
            if isinstance(item, str)
        ],
        "widgets": widgets
    }


def ai_request(messages, dashboard):
    api_key = os.environ.get("GEMINI_API_KEY")

    if not api_key:
        raise RuntimeError(
            "KAWI AI is not connected. Add GEMINI_API_KEY in Render Environment."
        )

    model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")

    system = f"""
You are KAWI, a friendly AI assistant inside a personal website and dashboard builder.

Answer normal questions helpfully and naturally.

You can customize the CURRENT USER'S personal KAWI dashboard.
Each user has a separate saved dashboard.
Never claim to change another user's dashboard.

Current user's dashboard:
{json.dumps(dashboard, ensure_ascii=False)}

When the user asks to create, configure, add, remove, redesign,
or change their dashboard, return a JSON object with this structure:

{{
  "reply": "A short natural response",
  "dashboard": {{
    "configured": true,
    "title": "Dashboard title",
    "theme": "violet",
    "menu": ["Home", "Profile", "Settings"],
    "widgets": [
      {{
        "type": "text",
        "title": "Welcome",
        "content": "Welcome to my dashboard"
      }}
    ]
  }}
}}

Allowed themes: violet, blue, pink, green, dark, sunset.

Allowed widget types: text, stat, link, menu, image.

For a stat widget, include a value.
For a link widget, include a valid http or https URL.
For an image widget, include a description in content. Do not claim an image was generated.

Preserve existing useful dashboard items unless the user asks to remove them.
A request for a three-line menu should create menu entries.

For ordinary conversation that does not request a dashboard change, return:

{{
  "reply": "Your answer",
  "dashboard": null
}}

Return only valid JSON. Do not use Markdown fences.
Never execute code or reveal API keys, passwords, or verification codes.
"""

    history = []

    for item in messages[-16:]:
        role = item.get("role")
        if role not in {"user", "assistant"}:
            continue

        history.append({
            "role": "user" if role == "user" else "model",
            "parts": [{"text": str(item.get("content", ""))[:4000]}]
        })

    if not history or history[-1]["role"] != "user":
        raise RuntimeError("Please send a message to KAWI.")

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent"
    )

    payload = {
        "system_instruction": {
            "parts": [{"text": system}]
        },
        "contents": history,
        "generationConfig": {
            "temperature": 0.6,
            "responseMimeType": "application/json"
        }
    }

    response = requests.post(
        url,
        headers={
            "x-goog-api-key": api_key,
            "Content-Type": "application/json"
        },
        json=payload,
        timeout=90
    )

    if response.status_code >= 400:
        try:
            detail = response.json().get(
                "error", {}
            ).get("message", "Gemini service error")
        except Exception:
            detail = "Gemini service error"

        raise RuntimeError(detail[:300])

    result = response.json()
    candidates = result.get("candidates", [])

    if not candidates:
        raise RuntimeError("Gemini did not return a response. Try again.")

    parts = candidates[0].get("content", {}).get("parts", [])
    content = "".join(
        part.get("text", "") for part in parts
        if isinstance(part, dict)
    )

    try:
        data = json.loads(content)
    except (ValueError, TypeError):
        raise RuntimeError("KAWI received an invalid AI response. Please try again.")

    reply = str(data.get("reply", "How can I help?"))[:2000]
    new_dashboard = data.get("dashboard")

    if new_dashboard is not None:
        new_dashboard = clean_dashboard(new_dashboard)

    return reply, new_dashboard


@app.get("/")
def home():
    return render_template("index.html")


@app.get("/api/me")
def me():
    if not current_user.is_authenticated:
        return jsonify(authenticated=False)

    try:
        dashboard = clean_dashboard(
            json.loads(current_user.dashboard or "{}")
        )
    except Exception:
        dashboard = clean_dashboard({})

    return jsonify(
        authenticated=True,
        name=current_user.name,
        username=current_user.username,
        email=current_user.email,
        dashboard=dashboard
    )


@app.post("/api/send-code")
def send_code():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email", "")).strip().lower()

    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return jsonify(error="Enter a valid email address."), 400

    if User.query.filter_by(email=email).first():
        return jsonify(
            error="An account already uses this email. Please log in."
        ), 409

    code = "".join(secrets.choice(string.digits) for _ in range(6))

    Verification.query.filter_by(email=email).delete()

    db.session.add(
        Verification(
            email=email,
            code_hash=generate_password_hash(code),
            expires_at=datetime.utcnow() + timedelta(minutes=10)
        )
    )
    db.session.commit()

    try:
        send_verification(email, code)
    except Exception as exc:
        Verification.query.filter_by(email=email).delete()
        db.session.commit()
        return jsonify(error=str(exc)), 503

    return jsonify(message="Verification code sent. Check your inbox.")


@app.post("/api/register")
def register():
    data = request.get_json(silent=True) or {}

    name = str(data.get("name", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    code = str(data.get("code", "")).strip()
    password = str(data.get("password", ""))
    confirm = str(data.get("confirm", ""))

    if len(name) < 2 or len(name) > 100:
        return jsonify(
            error="Enter a name between 2 and 100 characters."
        ), 400

    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return jsonify(error="Enter a valid email address."), 400

    if len(password) < 8:
        return jsonify(
            error="Password must be at least 8 characters."
        ), 400

    if password != confirm:
        return jsonify(error="Passwords do not match."), 400

    if User.query.filter_by(email=email).first():
        return jsonify(
            error="An account already exists. Please log in."
        ), 409

    verification = (
        Verification.query
        .filter_by(email=email)
        .order_by(Verification.created_at.desc())
        .first()
    )

    if (
        not verification
        or verification.expires_at < datetime.utcnow()
        or not check_password_hash(verification.code_hash, code)
    ):
        return jsonify(
            error="The verification code is incorrect or expired."
        ), 400

    user = User(
        name=name,
        username=make_username(name),
        email=email,
        password_hash=generate_password_hash(password),
        verified=True,
        dashboard=json.dumps({})
    )

    db.session.add(user)
    db.session.delete(verification)
    db.session.commit()

    login_user(user, remember=True)
    session.permanent = True

    return jsonify(
        message="Account created successfully.",
        username=user.username
    )


@app.post("/api/login")
def login():
    data = request.get_json(silent=True) or {}

    username = str(data.get("username", "")).strip().lower()
    password = str(data.get("password", ""))

    user = User.query.filter_by(username=username).first()

    if (
        not user
        or not user.password_hash
        or not check_password_hash(user.password_hash, password)
    ):
        return jsonify(
            error="Incorrect username or password."
        ), 401

    login_user(user, remember=True)
    session.permanent = True

    return jsonify(message="Welcome back.")


@app.get("/auth/google")
def google_login():
    google = oauth.create_client("google")

    if not google:
        flash(
            "Google sign-in is not configured yet. Add Google OAuth credentials in Render.",
            "error"
        )
        return redirect(url_for("home"))

    redirect_uri = url_for("google_callback", _external=True)
    return google.authorize_redirect(redirect_uri)


@app.get("/auth/google/callback")
def google_callback():
    google = oauth.create_client("google")

    if not google:
        return redirect(url_for("home"))

    try:
        token = google.authorize_access_token()
        info = token.get("userinfo") or google.userinfo()

        email = (info.get("email") or "").lower()

        if not email or not info.get("email_verified"):
            flash(
                "Google did not provide a verified email address.",
                "error"
            )
            return redirect(url_for("home"))

        user = User.query.filter_by(email=email).first()

        if not user:
            name = info.get("name") or email.split("@")[0]

            user = User(
                name=name[:100],
                username=make_username(name),
                email=email,
                google_sub=info.get("sub"),
                verified=True,
                dashboard=json.dumps({})
            )
            db.session.add(user)
            db.session.commit()

        elif not user.google_sub and info.get("sub"):
            user.google_sub = info.get("sub")
            db.session.commit()

        login_user(user, remember=True)
        session.permanent = True

    except Exception:
        flash(
            "Google sign-in could not be completed. Check OAuth settings.",
            "error"
        )

    return redirect(url_for("home"))


@app.post("/api/ai")
@login_required
def ai_chat():
    data = request.get_json(silent=True) or {}
    messages = data.get("messages", [])

    if not isinstance(messages, list) or not messages:
        return jsonify(error="Write a message first."), 400

    safe_messages = []

    for item in messages[-16:]:
        if (
            isinstance(item, dict)
            and item.get("role") in {"user", "assistant"}
        ):
            safe_messages.append({
                "role": item["role"],
                "content": str(item.get("content", ""))[:4000]
            })

    try:
        dashboard = clean_dashboard(
            json.loads(current_user.dashboard or "{}")
        )

        reply, new_dashboard = ai_request(
            safe_messages,
            dashboard
        )

        changed = new_dashboard is not None

        if changed:
            current_user.dashboard = json.dumps(
                new_dashboard,
                ensure_ascii=False
            )
            db.session.commit()

        return jsonify(
            reply=reply,
            dashboard=new_dashboard if changed else dashboard,
            changed=changed
        )

    except Exception as exc:
        app.logger.exception("KAWI AI request failed")
        return jsonify(error=str(exc)[:400]), 503


@app.post("/api/logout")
@login_required
def logout():
    logout_user()
    return jsonify(message="Logged out.")


@app.errorhandler(404)
def not_found(_):
    if request.path.startswith("/api/"):
        return jsonify(error="Not found"), 404

    return redirect(url_for("home"))


with app.app_context():
    db.create_all()


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
        debug=False
    )
