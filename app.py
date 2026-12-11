
import os
import re
import json
import uuid
from datetime import datetime, timedelta

import requests
from flask import Flask, render_template, request, jsonify, session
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


def make_section_id(name):
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:35]
    return f"{base or 'section'}-{uuid.uuid4().hex[:6]}"


def clean_dashboard(raw):
    if not isinstance(raw, dict):
        raw = {}

    allowed_themes = {"violet", "blue", "pink", "green", "dark", "sunset"}
    theme = raw.get("theme", "violet")
    if theme not in allowed_themes:
        theme = "violet"

    sections = []
    used_ids = set()
    used_names = set()

    raw_sections = raw.get("sections", [])
    if isinstance(raw_sections, list):
        for item in raw_sections[:30]:
            if not isinstance(item, dict):
                continue

            name = str(item.get("name", "")).strip()[:40]
            if not name or name.lower() in used_names:
                continue

            section_id = str(item.get("id", "")).strip()[:60]
            if not re.fullmatch(r"[a-zA-Z0-9_-]{1,60}", section_id):
                section_id = make_section_id(name)
            if section_id in used_ids:
                section_id = make_section_id(name)

            widgets = []
            raw_widgets = item.get("widgets", [])
            if isinstance(raw_widgets, list):
                for widget in raw_widgets[:40]:
                    if not isinstance(widget, dict):
                        continue

                    kind = widget.get("type", "text")
                    if kind not in {"text", "stat", "link", "menu", "image"}:
                        kind = "text"

                    cleaned = {
                        "type": kind,
                        "title": str(widget.get("title", ""))[:80],
                        "content": str(widget.get("content", ""))[:2000]
                    }

                    if kind == "link":
                        url = str(widget.get("url", ""))[:500]
                        if url.startswith(("https://", "http://")):
                            cleaned["url"] = url

                    if kind == "stat":
                        cleaned["value"] = str(widget.get("value", ""))[:100]

                    widgets.append(cleaned)

            sections.append({
                "id": section_id,
                "name": name,
                "widgets": widgets
            })
            used_ids.add(section_id)
            used_names.add(name.lower())

    # Preserve old saved menu items as independent sections.
    if not sections:
        old_menu = raw.get("menu", [])
        if isinstance(old_menu, list):
            for old_name in old_menu[:20]:
                if not isinstance(old_name, str):
                    continue
                name = old_name.strip()[:40]
                if name and name.lower() not in used_names:
                    sections.append({
                        "id": make_section_id(name),
                        "name": name,
                        "widgets": []
                    })
                    used_names.add(name.lower())

        # Preserve old dashboard widgets inside a legacy Dashboard section.
        old_widgets = raw.get("widgets", [])
        if isinstance(old_widgets, list) and old_widgets:
            sections.append({
                "id": make_section_id("Dashboard"),
                "name": "Dashboard",
                "widgets": old_widgets[:40]
            })

    return {
        "configured": bool(sections),
        "title": str(raw.get("title", ""))[:80],
        "theme": theme,
        "sections": sections
    }


def explicit_section_command(message, dashboard):
    text = message.strip().rstrip(".!?")
    updated = json.loads(json.dumps(dashboard))

    # Commands such as "add menu", "create a Settings section".
    match = re.fullmatch(
        r"(?:please\s+)?(?:add|create|make)\s+"
        r"(?:a\s+|the\s+)?(.+?)"
        r"(?:\s+section|\s+page)?",
        text,
        re.IGNORECASE
    )

    if match:
        name = match.group(1).strip().strip("\"'")
        if name and len(name) <= 40:
            existing = next(
                (s for s in updated["sections"]
                 if s["name"].lower() == name.lower()),
                None
            )
            if existing:
                return updated, f"{name} already exists."
            updated["sections"].append({
                "id": make_section_id(name),
                "name": name,
                "widgets": []
            })
            updated["configured"] = True
            return updated, f"{name} has been added as an independent section."

    match = re.fullmatch(
        r"(?:please\s+)?(?:remove|delete)\s+"
        r"(?:the\s+)?(.+?)"
        r"(?:\s+section|\s+page)?",
        text,
        re.IGNORECASE
    )

    if match:
        name = match.group(1).strip().strip("\"'")
        before = len(updated["sections"])
        updated["sections"] = [
            s for s in updated["sections"]
            if s["name"].lower() != name.lower()
        ]
        if len(updated["sections"]) != before:
            updated["configured"] = bool(updated["sections"])
            return updated, f"{name} has been removed."
        return updated, f"I couldn't find a section named {name}."

    return None, None


def ai_request(messages, dashboard, active_section_id=None):
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("KAWI AI is not connected. Check GROQ_API_KEY in Render.")

    model = os.environ.get("GROQ_MODEL", "openai/gpt-oss-20b")
    latest_message = str(messages[-1].get("content", "")).strip()

    direct_config, direct_reply = explicit_section_command(
        latest_message, dashboard
    )
    if direct_config is not None:
        return direct_reply, direct_config

    active_section = next(
        (s for s in dashboard["sections"] if s["id"] == active_section_id),
        None
    )

    system = f"""
You are KAWI, a friendly AI assistant and personal website builder.

CURRENT SAVED CONFIGURATION:
{json.dumps(dashboard, ensure_ascii=False)}

CURRENTLY OPEN SECTION:
{json.dumps(active_section, ensure_ascii=False) if active_section else "No section is open. The user is chatting from the main KAWI AI page."}

RULES:
1. Respond naturally to normal conversation, questions, jokes and opinions.
2. Do not treat ordinary conversation as a website-building command.
3. Never create sections unless the user explicitly asks.
4. Every section is independent and top-level. Never nest one section inside another.
5. "Add Menu", "Add Dashboard", and "Add Settings" create separate sections with those names.
6. When editing an open section, edit only that section. Preserve every other section exactly.
7. If no section is open and the user asks to add content but does not identify a section, ask which section they mean.
8. Do not create extra headings, labels, widgets, menu items or content that were not requested.
9. If the user asks for exact text, use only that text.
10. If the user requests three separate lines, create three separate text widgets.
11. Preserve existing section IDs and names.
12. Preserve the theme unless the user asks to change it.
13. A section should remain empty until the user asks to put content in it.
14. Do not claim to generate an image. An image widget can only describe the requested image.
15. Keep the reply natural, clear and concise.

ALLOWED THEMES: violet, blue, pink, green, dark, sunset.
ALLOWED WIDGET TYPES: text, stat, link, menu, image.

Return ONLY valid JSON:
{{
  "reply": "Your natural response",
  "dashboard": null
}}

For a configuration change, dashboard must contain the complete updated structure:
{{
  "reply": "Short confirmation",
  "dashboard": {{
    "configured": true,
    "title": "",
    "theme": "violet",
    "sections": [
      {{
        "id": "keep-existing-id",
        "name": "Section name",
        "widgets": [
          {{"type": "text", "title": "", "content": "Requested content"}}
        ]
      }}
    ]
  }}
}}

For ordinary conversation, dashboard must be null.
Never return Markdown fences.
"""

    history = [{"role": "system", "content": system}]
    for item in messages[-16:]:
        role = item.get("role")
        if role in {"user", "assistant"}:
            history.append({
                "role": role,
                "content": str(item.get("content", ""))[:4000]
            })

    if len(history) < 2 or history[-1]["role"] != "user":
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
        app.logger.error("Groq error %s: %s", response.status_code, response.text[:300])
        raise RuntimeError("The AI service is temporarily unavailable. Please try again.")

    choices = response.json().get("choices", [])
    if not choices:
        raise RuntimeError("KAWI did not return a response. Please try again.")

    content = choices[0].get("message", {}).get("content", "")
    try:
        result = json.loads(content)
    except (ValueError, TypeError):
        raise RuntimeError("KAWI could not process that response. Please try again.")

    reply = str(result.get("reply", "How can I help?"))[:2000]
    new_dashboard = result.get("dashboard")

    if new_dashboard is not None:
        new_dashboard = clean_dashboard(new_dashboard)

        # Protect existing sections from accidental deletion or replacement.
        old_by_id = {s["id"]: s for s in dashboard["sections"]}
        new_by_id = {s["id"]: s for s in new_dashboard["sections"]}

        for section_id, old_section in old_by_id.items():
            if section_id in new_by_id:
                continue
            # Only allow deletion when the user explicitly requested it.
            if not re.search(
                r"\b(remove|delete|clear)\b",
                latest_message,
                re.IGNORECASE
            ):
                new_dashboard["sections"].append(old_section)

    return reply, new_dashboard


@app.get("/")
def home():
    return render_template("index.html")


@app.get("/api/me")
def me():
    if not current_user.is_authenticated:
        return jsonify(authenticated=False)

    try:
        dashboard = clean_dashboard(json.loads(current_user.dashboard or "{}"))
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
        return jsonify(error="Username must be 3–40 characters and use letters, numbers or underscores."), 400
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
        dashboard=json.dumps(clean_dashboard({}))
    )

    try:
        db.session.add(user)
        db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception("Account creation failed")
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
    if not user or not user.password_hash or not check_password_hash(user.password_hash, password):
        return jsonify(error="Incorrect username or password."), 401

    login_user(user, remember=True)
    session.permanent = True
    return jsonify(message="Welcome back.", username=user.username)


@app.post("/api/ai")
@login_required
def ai_chat():
    data = request.get_json(silent=True) or {}
    messages = data.get("messages", [])
    active_section_id = str(data.get("active_section_id", ""))[:60]

    if not isinstance(messages, list) or not messages:
        return jsonify(error="Write a message first."), 400

    safe_messages = []
    for item in messages[-16:]:
        if isinstance(item, dict) and item.get("role") in {"user", "assistant"}:
            safe_messages.append({
                "role": item["role"],
                "content": str(item.get("content", ""))[:4000]
            })

    try:
        dashboard = clean_dashboard(json.loads(current_user.dashboard or "{}"))
        reply, new_dashboard = ai_request(
            safe_messages, dashboard, active_section_id
        )

        changed = new_dashboard is not None
        if changed:
            current_user.dashboard = json.dumps(new_dashboard, ensure_ascii=False)
            db.session.commit()
        else:
            new_dashboard = dashboard

        return jsonify(
            reply=reply,
            dashboard=new_dashboard,
            changed=changed
        )

    except Exception:
        db.session.rollback()
        app.logger.exception("KAWI AI request failed")
        return jsonify(error="KAWI couldn't complete that request. Please try again."), 503


@app.post("/api/logout")
@login_required
def logout():
    logout_user()
    session.clear()
    return jsonify(message="Logged out.")


@app.errorhandler(413)
def request_too_large(_):
    return jsonify(error="That request is too large."), 413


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
