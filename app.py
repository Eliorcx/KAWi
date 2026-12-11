
import os
import re
import json
import uuid
import base64
from datetime import datetime, timedelta

import requests
from flask import (
    Flask, render_template, request, jsonify, session,
    send_from_directory
)
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager, UserMixin, login_user, logout_user,
    login_required, current_user
)
from sqlalchemy import inspect, text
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

app.config.update(
    SQLALCHEMY_DATABASE_URI=db_url,
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get(
        "COOKIE_SECURE", "true"
    ).lower() == "true",
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),
)

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = "home"


# -------------------------
# ANDROID APP SERVICE WORKER
# -------------------------

@app.get("/service-worker.js")
def service_worker():
    response = send_from_directory(
        app.root_path,
        "service-worker.js",
        mimetype="application/javascript"
    )
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Cache-Control"] = "no-cache"
    return response


# -------------------------
# DATABASE MODEL
# -------------------------

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    username = db.Column(db.String(40), unique=True, nullable=False, index=True)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255))
    google_sub = db.Column(db.String(255), unique=True)
    verified = db.Column(db.Boolean, default=False, nullable=False)
    dashboard = db.Column(db.Text, default="{}", nullable=False)
    chat_history = db.Column(db.Text, default="[]", nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


@login_manager.user_loader
def load_user(user_id):
    try:
        return db.session.get(User, int(user_id))
    except (TypeError, ValueError):
        return None


# -------------------------
# SECTION FUNCTIONS
# -------------------------

def make_section_id(name):
    base = re.sub(
        r"[^a-z0-9]+", "-", name.lower()
    ).strip("-")[:35]

    return f"{base or 'section'}-{uuid.uuid4().hex[:6]}"


def clean_dashboard(raw):
    if not isinstance(raw, dict):
        raw = {}

    themes = {"violet", "blue", "pink", "green", "dark", "sunset"}
    theme = raw.get("theme", "violet")

    if theme not in themes:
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

            if (
                not re.fullmatch(r"[a-zA-Z0-9_-]{1,60}", section_id)
                or section_id in used_ids
            ):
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
                        "content": str(widget.get("content", ""))[:4000],
                    }

                    formatting = widget.get("format", "")

                    if formatting in {"bold", "italic", "underline"}:
                        cleaned["format"] = formatting

                    if kind == "link":
                        url = str(widget.get("url", ""))[:500]

                        if url.startswith(("https://", "http://")):
                            cleaned["url"] = url

                    if kind == "stat":
                        cleaned["value"] = str(
                            widget.get("value", "")
                        )[:100]

                    widgets.append(cleaned)

            sections.append({
                "id": section_id,
                "name": name,
                "widgets": widgets
            })

            used_ids.add(section_id)
            used_names.add(name.lower())

    return {
        "configured": bool(sections),
        "title": str(raw.get("title", ""))[:80],
        "theme": theme,
        "sections": sections,
    }


def explicit_section_command(message, dashboard, active_section_id=None):
    command = message.strip().rstrip(".!?")
    updated = json.loads(json.dumps(dashboard))

    if re.fullmatch(
        r"(?:please\s+)?(?:remove|delete|clear)\s+(?:all|every)\s+sections?",
        command,
        re.I
    ):
        updated["sections"] = []
        updated["configured"] = False
        return updated, "All sections have been removed."

    create = re.fullmatch(
        r"(?:please\s+)?(?:add|create|make)\s+(?:a\s+)?section\s+(?:named\s+|called\s+)?([a-zA-Z][a-zA-Z0-9 _-]{0,39})",
        command,
        re.I
    )

    if not create and not active_section_id:
        create = re.fullmatch(
            r"(?:please\s+)?(?:add|create)\s+(?:a\s+)?([a-zA-Z][a-zA-Z0-9_-]{0,39})",
            command,
            re.I
        )

    if create:
        name = create.group(1).strip()

        if any(
            s["name"].lower() == name.lower()
            for s in updated["sections"]
        ):
            return updated, f"{name} already exists."

        updated["sections"].append({
            "id": make_section_id(name),
            "name": name,
            "widgets": []
        })

        updated["configured"] = True
        return updated, f"{name} has been added."

    delete = re.fullmatch(
        r"(?:please\s+)?(?:remove|delete)\s+(?:the\s+)?(?:section\s+)?([a-zA-Z][a-zA-Z0-9 _-]{0,39}?)(?:\s+section)?",
        command,
        re.I
    )

    if delete:
        name = delete.group(1).strip()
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


# -------------------------
# AI RESPONSE FUNCTIONS
# -------------------------

def parse_ai_response(content):
    if isinstance(content, list):
        content = "".join(
            str(p.get("text", ""))
            for p in content
            if isinstance(p, dict)
        )

    content = str(content or "").strip()

    if not content:
        raise RuntimeError("KAWI returned an empty response.")

    cleaned = content

    if cleaned.startswith("```"):
        cleaned = re.sub(
            r"^```(?:json)?\s*", "", cleaned, flags=re.I
        )
        cleaned = re.sub(r"\s*```$", "", cleaned)

    try:
        parsed = json.loads(cleaned)

        if isinstance(parsed, dict) and "reply" in parsed:
            return (
                str(parsed.get("reply") or "How can I help?")[:2000],
                parsed.get("dashboard")
            )

    except (ValueError, TypeError):
        pass

    return content[:2000], None


def ai_request(messages, dashboard, active_section_id=None, image_data=None):
    api_key = os.environ.get("GROQ_API_KEY")

    if not api_key:
        raise RuntimeError(
            "KAWI AI is not connected. Check GROQ_API_KEY in Render."
        )

    text_model = os.environ.get(
        "GROQ_MODEL", "openai/gpt-oss-20b"
    )
    vision_model = os.environ.get(
        "GROQ_VISION_MODEL", "qwen/qwen3.8-27b"
    )

    latest = messages[-1].get("content", "")

    latest_text = (
        "The user sent an image."
        if isinstance(latest, list)
        else str(latest).strip()
    )

    direct_dashboard, direct_reply = explicit_section_command(
        latest_text, dashboard, active_section_id
    )

    if direct_dashboard is not None:
        return direct_reply, direct_dashboard

    active = next(
        (
            s for s in dashboard["sections"]
            if s["id"] == active_section_id
        ),
        None
    )

    system_prompt = f"""
You are KAWI, a friendly AI assistant and personal website builder.

SAVED CONFIGURATION:
{json.dumps(dashboard, ensure_ascii=False)}

OPEN SECTION:
{json.dumps(active, ensure_ascii=False) if active else "No section is open. The user is on the main KAWI AI page."}

Rules:
- Respond naturally to ordinary conversation and answer normal questions.
- Use the earlier conversation to understand follow-up instructions.
- Never create a section unless explicitly asked.
- A newly created section must start completely empty.
- Never add placeholder text, empty-state messages, instructions, default widgets, or automatic headings.
- When editing an open section, edit only that section.
- Never put instructions such as "make it bold" into the section.
- Apply formatting instructions to existing content.
- If the user says "add 0.01", add exactly "0.01".
- Preserve existing section names and IDs. Do not change unrelated sections.
- If no section is open and the user asks to add content, ask which section they mean.
- If an image is attached, inspect it as a reference.
- Keep replies concise and natural.
- Only return a dashboard object when an actual website configuration change is requested.
- For a configuration change, return JSON with "reply" and "dashboard".
- For ordinary chat, return plain text or JSON with "reply" and "dashboard": null.
- Do not use Markdown fences.

Allowed themes: violet, blue, pink, green, dark, sunset.
Allowed widget types: text, stat, link, menu, image.
A widget can use format: bold, italic, or underline.
For section edits, preserve the exact existing section ID and name and return the updated section.
"""

    history = [{"role": "system", "content": system_prompt}]

    for item in messages[-60:]:
        role = item.get("role")

        if role not in {"user", "assistant"}:
            continue

        content = item.get("content", "")

        if isinstance(content, list):
            content = "The user previously shared an image."

        history.append({
            "role": role,
            "content": str(content)[:4000]
        })

    if len(history) < 2 or history[-1]["role"] != "user":
        raise RuntimeError("Please send a message to KAWI.")

    if image_data:
        history[-1]["content"] = [
            {
                "type": "text",
                "text": latest_text or "Please inspect this image."
            },
            {
                "type": "image_url",
                "image_url": {"url": image_data}
            }
        ]

    response = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        },
        json={
            "model": vision_model if image_data else text_model,
            "messages": history,
            "temperature": 0.3
        },
        timeout=120,
    )

    if response.status_code >= 400:
        app.logger.error(
            "Groq error %s: %s",
            response.status_code,
            response.text[:1000]
        )
        raise RuntimeError(
            "The AI service is temporarily unavailable. Please try again."
        )

    choices = response.json().get("choices", [])

    if not choices:
        raise RuntimeError(
            "KAWI did not return a response. Please try again."
        )

    content = choices[0].get("message", {}).get("content", "")
    reply, proposed_dashboard = parse_ai_response(content)

    if proposed_dashboard is None:
        return reply, None

    proposed = clean_dashboard(proposed_dashboard)
    merged = json.loads(json.dumps(dashboard))

    if active:
        candidate = next(
            (
                s for s in proposed["sections"]
                if s["id"] == active_section_id
            ),
            None
        )

        if candidate:
            for index, section in enumerate(merged["sections"]):
                if section["id"] == active_section_id:
                    merged["sections"][index] = candidate
                    break

    merged["theme"] = proposed["theme"]
    merged["title"] = proposed["title"]
    merged["configured"] = bool(merged["sections"])

    return reply, clean_dashboard(merged)


# -------------------------
# CHAT HISTORY
# -------------------------

def get_chat_history(user):
    try:
        value = json.loads(user.chat_history or "[]")
        return value[-80:] if isinstance(value, list) else []
    except (ValueError, TypeError):
        return []


def save_chat_history(user, history):
    user.chat_history = json.dumps(
        history[-80:],
        ensure_ascii=False
    )


# -------------------------
# WEBSITE ROUTES
# -------------------------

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
        dashboard=dashboard,
        messages=get_chat_history(current_user),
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
            error="Username must be 3–40 characters and use letters, numbers or underscores."
        ), 400

    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return jsonify(error="Enter a valid email address."), 400

    if len(password) < 8:
        return jsonify(
            error="Password must be at least 8 characters."
        ), 400

    if password != confirm:
        return jsonify(error="Passwords do not match."), 400

    if User.query.filter_by(username=username).first():
        return jsonify(error="This username is already taken."), 409

    if User.query.filter_by(email=email).first():
        return jsonify(
            error="An account already uses this email address."
        ), 409

    user = User(
        name=username,
        username=username,
        email=email,
        password_hash=generate_password_hash(password),
        verified=True,
        dashboard=json.dumps(clean_dashboard({})),
        chat_history="[]",
    )

    try:
        db.session.add(user)
        db.session.commit()

    except Exception:
        db.session.rollback()
        app.logger.exception("Account creation failed")
        return jsonify(
            error="Account creation failed. Please try again."
        ), 500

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

    return jsonify(
        message="Welcome back.",
        username=user.username
    )


@app.post("/api/new-chat")
@login_required
def new_chat():
    current_user.chat_history = "[]"
    db.session.commit()
    return jsonify(messages=[])


@app.post("/api/ai")
@login_required
def ai_chat():
    data = request.get_json(silent=True) or {}

    active_section_id = str(
        data.get("active_section_id", "")
    )[:60]

    image_data = data.get("image_data")
    messages = data.get("messages", [])

    if not isinstance(messages, list) or not messages:
        return jsonify(error="Write a message first."), 400

    latest_user_message = None

    for item in reversed(messages):
        if isinstance(item, dict) and item.get("role") == "user":
            value = item.get("content", "")

            latest_user_message = (
                "The user sent an image."
                if isinstance(value, list)
                else str(value)[:4000]
            )
            break

    if latest_user_message is None:
        return jsonify(error="Please send a message."), 400

    if image_data:
        prefixes = (
            "data:image/jpeg;base64,",
            "data:image/png;base64,",
            "data:image/webp;base64,"
        )

        if (
            not isinstance(image_data, str)
            or not image_data.startswith(prefixes)
        ):
            return jsonify(
                error="Please upload a JPG, PNG or WEBP image."
            ), 400

        if len(image_data) > 3400000:
            return jsonify(
                error="That image is too large. Please choose a smaller image."
            ), 413

        try:
            base64.b64decode(
                image_data.split(",", 1)[1],
                validate=True
            )
        except Exception:
            return jsonify(
                error="The uploaded image could not be read."
            ), 400

    try:
        dashboard = clean_dashboard(
            json.loads(current_user.dashboard or "{}")
        )

        history = get_chat_history(current_user)

        history.append({
            "role": "user",
            "content": latest_user_message + (
                " [Image attached]" if image_data else ""
            )
        })

        ai_messages = history[-60:]

        if image_data:
            ai_messages[-1] = {
                "role": "user",
                "content": latest_user_message
            }

        reply, new_dashboard = ai_request(
            ai_messages,
            dashboard,
            active_section_id,
            image_data
        )

        changed = new_dashboard is not None

        if changed:
            current_user.dashboard = json.dumps(
                new_dashboard,
                ensure_ascii=False
            )
        else:
            new_dashboard = dashboard

        history.append({
            "role": "assistant",
            "content": reply
        })

        save_chat_history(current_user, history)
        db.session.commit()

        return jsonify(
            reply=reply,
            dashboard=new_dashboard,
            changed=changed,
            messages=history[-80:]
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
    session.clear()
    return jsonify(message="Logged out.")


# -------------------------
# ERROR HANDLERS
# -------------------------

@app.errorhandler(413)
def request_too_large(_):
    return jsonify(error="That request is too large."), 413


@app.errorhandler(404)
def not_found(_):
    if request.path.startswith("/api/"):
        return jsonify(error="Not found"), 404

    return render_template("index.html"), 404


# -------------------------
# DATABASE INITIALIZATION
# -------------------------

with app.app_context():
    db.create_all()

    columns = {
        column["name"]
        for column in inspect(db.engine).get_columns(
            User.__tablename__
        )
    }

    if "chat_history" not in columns:
        table_name = User.__tablename__

        with db.engine.begin() as connection:
            connection.execute(text(
                f"""ALTER TABLE "{table_name}"
                ADD COLUMN chat_history TEXT NOT NULL DEFAULT '[]'"""
            ))


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
        debug=False
    )
