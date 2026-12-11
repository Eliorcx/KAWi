
import os
import re
import json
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

app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024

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

    # Retained for existing database compatibility.
    google_sub = db.Column(db.String(255), unique=True)
    verified = db.Column(db.Boolean, default=False, nullable=False)

    dashboard = db.Column(db.Text, default="{}", nullable=False)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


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

    raw_widgets = raw.get("widgets", [])
    if not isinstance(raw_widgets, list):
        raw_widgets = []

    for item in raw_widgets[:40]:
        if not isinstance(item, dict):
            continue

        kind = item.get("type", "text")
        if kind not in {"text", "stat", "link", "menu", "image"}:
            kind = "text"

        widget = {
            "type": kind,
            "title": str(item.get("title", ""))[:80],
            "content": str(item.get("content", ""))[:2000]
        }

        if kind == "link":
            url = str(item.get("url", ""))[:500]
            if url.startswith(("https://", "http://")):
                widget["url"] = url

        if kind == "stat":
            widget["value"] = str(item.get("value", ""))[:100]

        widgets.append(widget)

    menu = raw.get("menu", [])
    if not isinstance(menu, list):
        menu = []

    clean_menu = []
    for item in menu[:20]:
        if isinstance(item, str):
            item = item.strip()[:40]
            if item and item not in clean_menu:
                clean_menu.append(item)

    return {
        "configured": bool(raw.get("configured", False)),
        "title": str(raw.get("title", ""))[:80],
        "theme": theme,
        "menu": clean_menu,
        "widgets": widgets
    }


def apply_explicit_menu_command(message, dashboard):
    """
    Apply clear menu additions/removals without allowing the AI
    to accidentally replace the user's existing menu.
    """
    text = message.strip()
    updated = dict(dashboard)
    menu = list(dashboard.get("menu", []))

    add_match = re.match(
        r"^(?:please\s+)?add\s+(.+?)(?:\s+to\s+(?:the\s+)?(?:main\s+)?menu)?[.!?]*$",
        text,
        re.IGNORECASE
    )

    remove_match = re.match(
        r"^(?:please\s+)?remove\s+(.+?)(?:\s+from\s+(?:the\s+)?(?:main\s+)?menu)?[.!?]*$",
        text,
        re.IGNORECASE
    )

    if add_match:
        item = add_match.group(1).strip().strip("\"'")
        if item and len(item) <= 40:
            existing = {value.lower() for value in menu}
            if item.lower() not in existing:
                menu.append(item)
            updated["menu"] = menu[:20]
            updated["configured"] = True
            return updated

    if remove_match:
        item = remove_match.group(1).strip().strip("\"'")
        if item:
            updated["menu"] = [
                value for value in menu
                if value.lower() != item.lower()
            ]
            return updated

    return None


def ai_request(messages, dashboard):
    api_key = os.environ.get("GROQ_API_KEY")

    if not api_key:
        raise RuntimeError(
            "KAWI AI is not connected. Check GROQ_API_KEY in Render."
        )

    model = os.environ.get("GROQ_MODEL", "openai/gpt-oss-20b")

    latest_message = str(messages[-1].get("content", "")).strip()

    explicit_menu_change = apply_explicit_menu_command(
        latest_message,
        dashboard
    )

    system = f"""
You are KAWI, a friendly and intelligent AI assistant and personal
website builder.

IMPORTANT: Follow the user's actual instructions. Never make your
own design decisions when the user has already specified what they want.

CURRENT SAVED CONFIGURATION:
{json.dumps(dashboard, ensure_ascii=False)}

YOUR TWO RESPONSIBILITIES:

1. NORMAL CONVERSATION
Respond naturally to ordinary messages, questions, greetings,
opinions, jokes and statements.

For example, if the user says "I hate you", respond naturally and
kindly. Do not treat it as a dashboard command.
Do not return an error just because the message is emotional,
informal, short or unusual.

2. CONFIGURATION
When the user asks you to create or change something, make the
actual requested configuration change.

STRICT CONFIGURATION RULES:

- ADD means add. Never replace existing menu items when the user
  asks to add an item.
- REMOVE means remove only the item requested.
- Never invent menu items, sections, headings, buttons or content.
- Never replace the entire main menu unless the user explicitly
  asks you to replace it.
- Preserve all existing configuration not mentioned by the user.
- If the user asks for Dashboard, add Dashboard.
- If the user asks for Settings, add Settings.
- If the user asks for Photos, add Photos.
- Do not add any of those options unless requested.
- The main menu is separate from dashboard content.
- Adding a menu option does not automatically create unrelated
  dashboard content.

CONTENT RULES:

- If the user asks for three lines, create exactly three separate
  text widgets, one for each line.
- Each requested line must be its own content block.
- Do not add headings or explanations unless requested.
- If the user says "put only this text", use only the exact text
  they supplied.
- Do not add titles, labels or extra words to exact-text requests.
- Do not turn an instruction into a heading.
- Do not display the user's instruction as content unless they
  explicitly ask you to display those exact words.
- If the user asks to edit one section, do not modify other sections.

AVAILABLE THEMES:
violet, blue, pink, green, dark, sunset.

AVAILABLE WIDGET TYPES:
text, stat, link, menu, image.

For a text widget, use:
{{"type":"text","title":"","content":"Exact requested text"}}

For multiple separate lines, use multiple text widgets.

For an image widget, describe the requested image in content.
Do not claim an image has actually been generated.

RESPONSE FORMAT:

Always return valid JSON in this structure:

{{
  "reply": "A natural response to the user",
  "dashboard": null
}}

For a real configuration change, return the complete updated
configuration in the dashboard field:

{{
  "reply": "A short confirmation",
  "dashboard": {{
    "configured": true,
    "title": "",
    "theme": "violet",
    "menu": [],
    "widgets": []
  }}
}}

The dashboard field must be null for ordinary conversation.

Never return Markdown fences.
Never reveal passwords, API keys or private information.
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

    if not history or history[-1]["role"] != "user":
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
        try:
            detail = response.json().get("error", {}).get(
                "message", "Groq service error"
            )
        except Exception:
            detail = "Groq service error"

        app.logger.error(
            "Groq API error %s: %s",
            response.status_code,
            detail[:300]
        )

        raise RuntimeError(
            f"AI service error ({response.status_code}). Please try again."
        )

    result = response.json()
    choices = result.get("choices", [])

    if not choices:
        raise RuntimeError("KAWI did not return a response. Try again.")

    content = choices[0].get("message", {}).get("content", "")

    if not content:
        raise RuntimeError("KAWI returned an empty response. Try again.")

    try:
        data = json.loads(content)
    except (ValueError, TypeError):
        raise RuntimeError("KAWI could not process that response. Try again.")

    reply = str(data.get("reply", "How can I help?"))[:2000]
    new_dashboard = data.get("dashboard")

    if explicit_menu_change is not None:
        new_dashboard = explicit_menu_change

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
        return jsonify(error="Incorrect username or password."), 401

    login_user(user, remember=True)
    session.permanent = True

    return jsonify(
        message="Welcome back.",
        username=user.username
    )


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


@app.post("/api/transcribe")
@login_required
def transcribe_audio():
    api_key = os.environ.get("GROQ_API_KEY")

    if not api_key:
        return jsonify(
            error="Voice transcription is not connected. Check the Groq API configuration."
        ), 503

    audio = request.files.get("audio")

    if not audio or not audio.filename:
        return jsonify(error="No voice recording was received."), 400

    # Accept common browser recording formats.
    allowed_extensions = {
        "webm", "mp3", "mp4", "mpeg", "mpga",
        "m4a", "ogg", "wav", "flac"
    }

    extension = audio.filename.rsplit(".", 1)[-1].lower() if "." in audio.filename else ""

    mime_type = (audio.mimetype or "").lower().split(";")[0].strip()

    mime_extensions = {
        "audio/webm": "webm",
        "audio/mp4": "mp4",
        "video/mp4": "mp4",
        "audio/mpeg": "mp3",
        "audio/mp3": "mp3",
        "audio/ogg": "ogg",
        "audio/wav": "wav",
        "audio/x-wav": "wav",
        "audio/flac": "flac",
        "audio/mp4a-latm": "m4a"
    }

    if extension not in allowed_extensions:
        extension = mime_extensions.get(mime_type, "")

    if not extension:
        return jsonify(
            error="Unsupported recording format. Please record again."
        ), 400

    audio_data = audio.read()

    if not audio_data:
        return jsonify(error="The voice recording is empty."), 400

    if len(audio_data) > 25 * 1024 * 1024:
        return jsonify(error="The recording is too large. Please record a shorter message."), 413

    model = os.environ.get(
        "GROQ_TRANSCRIPTION_MODEL",
        "whisper-large-v3-turbo"
    )

    try:
        response = requests.post(
            "https://api.groq.com/openai/v1/audio/transcriptions",
            headers={
                "Authorization": f"Bearer {api_key}"
            },
            files={
                "file": (
                    f"recording.{extension}",
                    audio_data,
                    mime_type or "application/octet-stream"
                )
            },
            data={
                "model": model,
                "response_format": "json"
            },
            timeout=120
        )

        if response.status_code >= 400:
            app.logger.error(
                "Groq transcription error %s: %s",
                response.status_code,
                response.text[:300]
            )
            return jsonify(
                error="Voice transcription failed. Please try recording again."
            ), 502

        result = response.json()
        transcript = str(result.get("text", "")).strip()

        if not transcript:
            return jsonify(
                error="No speech was detected. Please try again."
            ), 422

        return jsonify(transcript=transcript)

    except requests.Timeout:
        return jsonify(
            error="Voice transcription took too long. Please try again."
        ), 504

    except requests.RequestException:
        app.logger.exception("Voice transcription connection failed")
        return jsonify(
            error="Could not connect to the voice service. Please try again."
        ), 502

    except Exception:
        app.logger.exception("Unexpected voice transcription error")
        return jsonify(
            error="Voice transcription failed. Please try again."
        ), 500


@app.post("/api/logout")
@login_required
def logout():
    logout_user()
    return jsonify(message="Logged out.")


@app.errorhandler(413)
def request_too_large(_):
    return jsonify(
        error="The uploaded recording is too large. Please record a shorter message."
    ), 413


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
