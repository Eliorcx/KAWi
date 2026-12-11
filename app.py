
import os
import re
import json
import uuid
from datetime import datetime, timedelta

import requests
from flask import Flask, render_template, request, jsonify, session
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager,
    UserMixin,
    login_user,
    logout_user,
    login_required,
    current_user
)
from werkzeug.security import generate_password_hash, check_password_hash


app = Flask(__name__)

app.config["SECRET_KEY"] = os.environ.get(
    "SECRET_KEY",
    "change-this-secret-before-deploying"
)
app.config["MAX_CONTENT_LENGTH"] = 4 * 1024 * 1024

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


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


def clean_widget(item):
    if not isinstance(item, dict):
        return None

    kind = str(item.get("type", "text")).lower()

    if kind not in {"text", "stat", "link", "image"}:
        kind = "text"

    widget = {
        "type": kind,
        "title": str(item.get("title", ""))[:80],
        "content": str(item.get("content", ""))[:2000]
    }

    if kind == "stat":
        widget["value"] = str(item.get("value", ""))[:100]

    if kind == "link":
        url = str(item.get("url", ""))[:500]
        if url.startswith(("https://", "http://")):
            widget["url"] = url

    return widget


def clean_dashboard(raw):
    if not isinstance(raw, dict):
        raw = {}

    themes = {"violet", "blue", "pink", "green", "dark", "sunset"}
    theme = raw.get("theme", "violet")

    if theme not in themes:
        theme = "violet"

    sections = []
    raw_sections = raw.get("sections", [])

    if isinstance(raw_sections, list):
        for item in raw_sections[:30]:
            if not isinstance(item, dict):
                continue

            name = str(item.get("name", "")).strip()[:60]
            if not name:
                continue

            section_id = str(item.get("id", "")).strip()[:80]
            if not re.fullmatch(r"[a-zA-Z0-9_-]+", section_id):
                section_id = uuid.uuid4().hex[:12]

            widgets = []
            raw_widgets = item.get("widgets", [])

            if isinstance(raw_widgets, list):
                for widget in raw_widgets[:40]:
                    cleaned = clean_widget(widget)
                    if cleaned:
                        widgets.append(cleaned)

            sections.append({
                "id": section_id,
                "name": name,
                "widgets": widgets
            })

    # Preserve older saved content by migrating it into a section.
    if not sections:
        old_menu = raw.get("menu", [])
        old_widgets = raw.get("widgets", [])

        if isinstance(old_menu, list):
            for name in old_menu[:20]:
                if not isinstance(name, str):
                    continue

                name = name.strip()[:60]
                if name:
                    sections.append({
                        "id": uuid.uuid4().hex[:12],
                        "name": name,
                        "widgets": []
                    })

        if isinstance(old_widgets, list) and old_widgets:
            migrated = []

            for widget in old_widgets[:40]:
                cleaned = clean_widget(widget)
                if cleaned:
                    migrated.append(cleaned)

            if migrated:
                sections.append({
                    "id": uuid.uuid4().hex[:12],
                    "name": "Dashboard",
                    "widgets": migrated
                })

    return {
        "configured": bool(sections),
        "title": str(raw.get("title", ""))[:80],
        "theme": theme,
        "sections": sections
    }


def find_section(dashboard, name):
    wanted = name.strip().lower()

    for section in dashboard["sections"]:
        if section["name"].lower() == wanted:
            return section

    return None


def explicit_section_command(message, dashboard):
    """
    Handle straightforward add/remove section commands directly.
    """
    text = message.strip().rstrip(".!?").strip()

    add_match = re.fullmatch(
        r"(?:please\s+)?add\s+(?:a\s+)?(.+?)(?:\s+section)?",
        text,
        re.IGNORECASE
    )

    remove_match = re.fullmatch(
        r"(?:please\s+)?remove\s+(?:the\s+)?(.+?)(?:\s+section)?",
        text,
        re.IGNORECASE
    )

    updated = json.loads(json.dumps(dashboard))

    if add_match:
        name = add_match.group(1).strip().strip("\"'")[:60]

        if not name:
            return None

        if not find_section(updated, name):
            updated["sections"].append({
                "id": uuid.uuid4().hex[:12],
                "name": name,
                "widgets": []
            })

        updated["configured"] = bool(updated["sections"])
        return updated, f"{name} section added."

    if remove_match:
        name = remove_match.group(1).strip().strip("\"'")

        if not name:
            return None

        before = len(updated["sections"])
        updated["sections"] = [
            section for section in updated["sections"]
            if section["name"].lower() != name.lower()
        ]

        if len(updated["sections"]) == before:
            return updated, f"I couldn't find a section named {name}."

        updated["configured"] = bool(updated["sections"])
        return updated, f"{name} section removed."

    return None


def ai_request(messages, dashboard):
    api_key = os.environ.get("GROQ_API_KEY")

    if not api_key:
        raise RuntimeError("KAWI AI is not connected. Check GROQ_API_KEY in Render.")

    model = os.environ.get("GROQ_MODEL", "openai/gpt-oss-20b")
    latest_message = str(messages[-1].get("content", "")).strip()

    explicit_change = explicit_section_command(latest_message, dashboard)

    if explicit_change:
        updated, reply = explicit_change
        return reply, updated

    system = f"""
You are KAWI, a friendly AI assistant and personal website builder.

Respond naturally to ordinary conversation, questions, greetings,
opinions, jokes and statements. Do not treat every message as a
website-building instruction.

CURRENT SAVED CONFIGURATION:
{json.dumps(dashboard, ensure_ascii=False)}

SECTION RULES:

1. The website starts with no user-created sections.
2. Only create a section when the user explicitly requests it.
3. Every section is independent and top-level.
4. Examples: Menu, Dashboard, Settings, Photos.
5. Do not automatically create any section.
6. Adding a section must not add unrelated sections.
7. Never delete or replace existing sections unless requested.
8. Preserve all sections and their content unless the user asks
   to change them.
9. When the user asks to put content inside a section, edit only
   that section.
10. If the target section does not exist, ask whether they want
    it created. Do not silently create it.
11. When the user says "add menu", create a top-level section
    named Menu. Do not create a list of menu items.
12. When the user says "add dashboard", create a top-level
    section named Dashboard.
13. When the user says "add settings", create a top-level
    section named Settings.

CONTENT RULES:

- Each requested text line should be a separate text widget.
- Do not add headings or explanations unless requested.
- For exact-text requests, preserve the supplied words.
- Do not turn instructions into displayed content.
- Do not invent buttons, links, images, or content.
- Do not claim an image was generated when it was not.
- Do not add content the user did not request.

AVAILABLE THEMES:
violet, blue, pink, green, dark, sunset.

AVAILABLE WIDGET TYPES:
text, stat, link, image.

TEXT WIDGET:
{{"type":"text","title":"","content":"Requested text"}}

Return valid JSON only:

{{
  "reply": "Natural response to the user",
  "dashboard": null
}}

For a configuration change, return the complete updated configuration:

{{
  "reply": "Short confirmation",
  "dashboard": {{
    "configured": true,
    "title": "",
    "theme": "violet",
    "sections": [
      {{
        "id": "unique-section-id",
        "name": "Section name",
        "widgets": []
      }}
    ]
  }}
}}

The dashboard field must be null for ordinary conversation.
Never use Markdown fences.
Never reveal secrets or private information.
"""

    history = [{"role": "system", "content": system}]

    for item in messages[-16:]:
        role = item.get("role")

        if role not in {"user", "assistant"}:
            continue

        history.append({
            "role": role,
            "content": str(item.get("content", ""))[:4000]
        })

    if history[-1]["role"] != "user":
        raise RuntimeError("Please send a message to KAWI.")

    response = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        },
        json={
            "model": model,
            "messages": history,
            "temperature": 0.3,
            "response_format": {"type": "json_object"}
        },
        timeout=90
    )

    if response.status_code >= 400:
        app.logger.error(
            "Groq API error %s: %s",
            response.status_code,
            response.text[:300]
        )
        raise RuntimeError("The AI service could not complete your request.")

    result = response.json()
    choices = result.get("choices", [])

    if not choices:
        raise RuntimeError("KAWI did not return a response. Try again.")

    content = choices[0].get("message", {}).get("content", "")

    try:
        data = json.loads(content)
    except (ValueError, TypeError):
        raise RuntimeError("KAWI could not process that response. Try again.")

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


@app.post("/api/register")
def register():
    data = request.get_json(silent=True) or {}

    username = str(data.get("username", "")).strip().lower()
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))
    confirm = str(data.get("confirm", ""))

    if not re.fullmatch(r"[a-z0-9_]{3,40}", username):
        return jsonify(
            error="Username must be 3–40 characters and contain only letters, numbers, or underscores."
        ), 400

    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return jsonify(error="Enter a valid email address."), 400

    if len(password) < 8:
        return jsonify(error="Password must be at least 8 characters."), 400

    if password != confirm:
        return jsonify(error="Passwords do not match."), 400

    if User.query.filter_by(username=username).first():
        return jsonify(error="This username is already taken."), 409

    if User.query.filter_by(email=email).first():
        return jsonify(error="An account already uses this email address."), 409

    user = User(
        name=username,
        username=username,
        email=email,
        password_hash=generate_password_hash(password),
        verified=True,
        dashboard=json.dumps({})
    )

    try:
        db.session.add(user)
        db.session.commit()
    except Exception:
        db.session.rollback()
        return jsonify(error="Account creation failed. Please try again."), 500

    login_user(user, remember=True)
    session.permanent = True

    return jsonify(message="Account created successfully.", username=user.username)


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
        return jsonify(error="Incorrect username or password."), 401

    login_user(user, remember=True)
    session.permanent = True

    return jsonify(message="Welcome back.", username=user.username)


@app.post("/api/ai")
@login_required
def ai_chat():
    data = request.get_json(silent=True) or {}
    messages = data.get("messages", [])

    if not isinstance(messages, list) or not messages:
        return jsonify(error="Write a message first."), 400

    safe_messages = []

    for item in messages[-16:]:
        if isinstance(item, dict) and item.get("role") in {"user", "assistant"}:
            safe_messages.append({
                "role": item["role"],
                "content": str(item.get("content", ""))[:4000]
            })

    if not safe_messages or safe_messages[-1]["role"] != "user":
        return jsonify(error="Please send a message."), 400

    try:
        dashboard = clean_dashboard(
            json.loads(current_user.dashboard or "{}")
        )

        reply, new_dashboard = ai_request(safe_messages, dashboard)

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

    except Exception:
        db.session.rollback()
        app.logger.exception("KAWI AI request failed")
        return jsonify(
            error="KAWI couldn't complete that request. Please try again."
        ), 503


@app.post("/api/logout")
@login_required
def logout():
    logout_user()
    return jsonify(message="Logged out.")


@app.errorhandler(413)
def request_too_large(_):
    return jsonify(error="The submitted request is too large."), 413


@app.errorhandler(404)
def not_found(_):
    if request.path.startswith("/api/"):
        return jsonify(error="Not found"), 404
    return render_template("index.html"), 404


with app.app_context():
    db.create_all()


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
        debug=False
    )
