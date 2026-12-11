
import os
import reh
import json
import uuid
import base64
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
from sqlalchemy import inspect, text
from werkzeug.security import generate_password_hash, check_password_hash


app = Flask(__name__)

app.config["SECRET_KEY"] = os.environ.get(
    "SECRET_KEY", "change-this-secret-before-deploying"
)
app.config["MAX_CONTENT_LENGTH"] = 4 * 1024 * 1024

db_url = os.environ.get("DATABASE_URL", "sqlite:///kawi.db")

if db_url.startswith("postgres://"):
    db_url = db_url.replace(
        "postgres://", "postgresql+psycopg://", 1
    )
elif db_url.startswith("postgresql://"):
    db_url = db_url.replace(
        "postgresql://", "postgresql+psycopg://", 1
    )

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


# --------------------------------------------------
# DATABASE
# --------------------------------------------------

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    username = db.Column(
        db.String(40), unique=True, nullable=False, index=True
    )
    email = db.Column(
        db.String(255), unique=True, nullable=False, index=True
    )
    password_hash = db.Column(db.String(255))
    google_sub = db.Column(db.String(255), unique=True)
    verified = db.Column(db.Boolean, default=False, nullable=False)

    dashboard = db.Column(db.Text, default="{}", nullable=False)

    # Stores the user's recent KAWI conversation.
    chat_history = db.Column(db.Text, default="[]", nullable=False)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


# --------------------------------------------------
# SECTION HELPERS
# --------------------------------------------------

def make_section_id(name):
    base = re.sub(
        r"[^a-z0-9]+", "-", name.lower()
    ).strip("-")[:35]

    return f"{base or 'section'}-{uuid.uuid4().hex[:6]}"


def clean_dashboard(raw):
    """
    Only keep sections that actually exist.

    New sections have an empty widgets list.
    No automatic Dashboard, Menu, Item or placeholder
    sections are created.
    """

    if not isinstance(raw, dict):
        raw = {}

    allowed_themes = {
        "violet", "blue", "pink", "green", "dark", "sunset"
    }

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

            if not re.fullmatch(
                r"[a-zA-Z0-9_-]{1,60}", section_id
            ):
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

                    if kind not in {
                        "text", "stat", "link", "menu", "image"
                    }:
                        kind = "text"

                    cleaned = {
                        "type": kind,
                        "title": str(
                            widget.get("title", "")
                        )[:80],
                        "content": str(
                            widget.get("content", "")
                        )[:4000]
                    }

                    formatting = widget.get("format", "")

                    if formatting in {
                        "bold", "italic", "underline"
                    }:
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
        "sections": sections
    }


def explicit_section_command(message, dashboard, active_section_id=None):
    """
    Handle section creation and deletion directly.

    This prevents ordinary instructions such as
    'add 0.01 inside hello' from creating sections.
    """

    text_message = message.strip().rstrip(".!?")
    updated = json.loads(json.dumps(dashboard))

    # Remove every section.
    remove_all = re.fullmatch(
        r"(?:please\s+)?(?:remove|delete|clear)\s+"
        r"(?:all|every)\s+sections?",
        text_message,
        re.IGNORECASE
    )

    if remove_all:
        updated["sections"] = []
        updated["configured"] = False

        return updated, "All sections have been removed."

    # Create a section using an explicit section name.
    named_create = re.fullmatch(
        r"(?:please\s+)?(?:add|create|make)\s+"
        r"(?:a\s+)?section\s+(?:named\s+|called\s+)?"
        r"([a-zA-Z][a-zA-Z0-9 _-]{0,39})",
        text_message,
        re.IGNORECASE
    )

    # Short command such as "add hello".
    short_create = None

    if not active_section_id:
        short_create = re.fullmatch(
            r"(?:please\s+)?(?:add|create|make)\s+"
            r"(?:a\s+)?([a-zA-Z][a-zA-Z0-9_-]{0,39})",
            text_message,
            re.IGNORECASE
        )

    match = named_create or short_create

    if match:
        name = match.group(1).strip()

        existing = next(
            (
                section for section in updated["sections"]
                if section["name"].lower() == name.lower()
            ),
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

        return updated, f"{name} has been added."

    # Delete one section only when clearly identified.
    named_delete = re.fullmatch(
        r"(?:please\s+)?(?:remove|delete)\s+"
        r"(?:the\s+)?(?:section\s+)?"
        r"([a-zA-Z][a-zA-Z0-9 _-]{0,39})"
        r"(?:\s+section)?",
        text_message,
        re.IGNORECASE
    )

    if named_delete:
        name = named_delete.group(1).strip()

        before = len(updated["sections"])

        updated["sections"] = [
            section for section in updated["sections"]
            if section["name"].lower() != name.lower()
        ]

        if len(updated["sections"]) != before:
            updated["configured"] = bool(updated["sections"])

            return updated, f"{name} has been removed."

        return updated, f"I couldn't find a section named {name}."

    return None, None


# --------------------------------------------------
# AI
# --------------------------------------------------

def ai_request(messages, dashboard, active_section_id=None,
               image_data=None):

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

    latest_content = messages[-1].get("content", "")

    if isinstance(latest_content, list):
        latest_message = "The user sent an image."
    else:
        latest_message = str(latest_content).strip()

    # Handle section commands before calling the AI.
    direct_config, direct_reply = explicit_section_command(
        latest_message,
        dashboard,
        active_section_id
    )

    if direct_config is not None:
        return direct_reply, direct_config

    active_section = next(
        (
            section for section in dashboard["sections"]
            if section["id"] == active_section_id
        ),
        None
    )

    system = f"""
You are KAWI, a friendly AI assistant and personal website builder.

CURRENT SAVED CONFIGURATION:
{json.dumps(dashboard, ensure_ascii=False)}

CURRENTLY OPEN SECTION:
{json.dumps(active_section, ensure_ascii=False) if active_section else "No section is open. The user is chatting from the main KAWI AI page."}

IMPORTANT RULES:

1. Respond naturally to ordinary conversation.
2. Remember the earlier messages in the conversation.
3. Understand follow-up instructions using the previous conversation.
4. Never create a section unless the user explicitly asks.
5. Sections are independent top-level sections.
6. A newly created section must start completely empty.
7. Never add placeholder text, empty-state messages, instructions,
   default widgets, or extra headings to an empty section.
8. When editing an open section, edit only that section.
9. Never put instructions such as "make it bold" into the section.
10. Apply formatting instructions to the existing content.
11. If the user says "make it bold", apply bold formatting
    to the relevant existing content.
12. If the user says "add 0.01", add exactly 0.01.
13. Preserve the existing section name and ID.
14. Never create a new section just because the user asks
    to add content.
15. If no section is open and the user asks to add content,
    ask which section they mean.
16. Do not change unrelated sections.
17. Do not invent additional content.
18. If an image is attached, inspect it and use it as a reference
    for the user's request.
19. Keep the reply short and natural.
20. Do not claim that an image was added to a section unless
    the configuration actually contains the requested change.

ALLOWED THEMES:
violet, blue, pink, green, dark, sunset.

ALLOWED WIDGET TYPES:
text, stat, link, menu, image.

FORMATTING:
A widget may contain:
- "format": "bold"
- "format": "italic"
- "format": "underline"

Return ONLY valid JSON.

For ordinary conversation, return:
{{
  "reply": "Your natural response",
  "dashboard": null
}}

For a section content change, return the complete configuration:
{{
  "reply": "Short confirmation",
  "dashboard": {{
    "configured": true,
    "title": "",
    "theme": "violet",
    "sections": [
      {{
        "id": "EXACT_EXISTING_SECTION_ID",
        "name": "EXACT_EXISTING_SECTION_NAME",
        "widgets": [
          {{
            "type": "text",
            "title": "",
            "content": "Requested content",
            "format": "bold"
          }}
        ]
      }}
    ]
  }}
}}

Do not return Markdown fences.
"""

    history = [
        {"role": "system", "content": system}
    ]

    for item in messages[-60:]:
        role = item.get("role")

        if role not in {"user", "assistant"}:
            continue

        content = item.get("content", "")

        if isinstance(content, list):
            # Only the newest image is sent as an image.
            # Older image messages are kept as text references.
            content = "The user previously shared an image."

        history.append({
            "role": role,
            "content": str(content)[:4000]
        })

    if len(history) < 2 or history[-1]["role"] != "user":
        raise RuntimeError("Please send a message to KAWI.")

    # Attach an image to the latest user message.
    if image_data:
        history[-1]["content"] = [
            {
                "type": "text",
                "text": latest_message or "Please inspect this image."
            },
            {
                "type": "image_url",
                "image_url": {
                    "url": image_data
                }
            }
        ]

    selected_model = vision_model if image_data else text_model

    response = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        },
        json={
            "model": selected_model,
            "messages": history,
            "temperature": 0.3,
            "response_format": {
                "type": "json_object"
            }
        },
        timeout=120
    )

    if response.status_code >= 400:
        app.logger.error(
            "Groq error %s: %s",
            response.status_code,
            response.text[:500]
        )

        raise RuntimeError(
            "The AI service is temporarily unavailable. Please try again."
        )

    choices = response.json().get("choices", [])

    if not choices:
        raise RuntimeError(
            "KAWI did not return a response. Please try again."
        )

    content = choices[0].get(
        "message", {}
    ).get("content", "")

    try:
        result = json.loads(content)
    except (ValueError, TypeError):
        raise RuntimeError(
            "KAWI could not process that response. Please try again."
        )

    reply = str(
        result.get("reply", "How can I help?")
    )[:2000]

    proposed_dashboard = result.get("dashboard")

    if proposed_dashboard is None:
        return reply, None

    proposed = clean_dashboard(proposed_dashboard)

    # The AI can edit the active section's content,
    # but it cannot accidentally replace or delete other sections.
    merged = json.loads(json.dumps(dashboard))

    if active_section:
        proposed_section = next(
            (
                section for section in proposed["sections"]
                if section["id"] == active_section_id
            ),
            None
        )

        if proposed_section:
            for index, section in enumerate(merged["sections"]):
                if section["id"] == active_section_id:
                    merged["sections"][index] = proposed_section
                    break

    merged["theme"] = proposed["theme"]
    merged["title"] = proposed["title"]
    merged["configured"] = bool(merged["sections"])

    return reply, clean_dashboard(merged)


# --------------------------------------------------
# CHAT HISTORY
# --------------------------------------------------

def get_chat_history(user):
    try:
        history = json.loads(user.chat_history or "[]")

        if isinstance(history, list):
            return history[-80:]

    except (ValueError, TypeError):
        pass

    return []


def save_chat_history(user, history):
    user.chat_history = json.dumps(
        history[-80:],
        ensure_ascii=False
    )


# --------------------------------------------------
# MAIN WEBSITE
# --------------------------------------------------

@app.get("/")
def home():
    return render_template("index.html")


# --------------------------------------------------
# CURRENT USER
# --------------------------------------------------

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
        messages=get_chat_history(current_user)
    )


# --------------------------------------------------
# REGISTER
# --------------------------------------------------

@app.post("/api/register")
def register():

    data = request.get_json(silent=True) or {}

    username = str(
        data.get("username", "")
    ).strip().lower()

    email = str(
        data.get("email", "")
    ).strip().lower()

    password = str(data.get("password", ""))
    confirm = str(data.get("confirm", ""))

    if not re.fullmatch(r"[a-z0-9_]{3,40}", username):
        return jsonify(
            error="Username must be 3–40 characters and use letters, numbers or underscores."
        ), 400

    if not re.fullmatch(
        r"[^@\s]+@[^@\s]+\.[^@\s]+", email
    ):
        return jsonify(
            error="Enter a valid email address."
        ), 400

    if len(password) < 8:
        return jsonify(
            error="Password must be at least 8 characters."
        ), 400

    if password != confirm:
        return jsonify(
            error="Passwords do not match."
        ), 400

    if User.query.filter_by(username=username).first():
        return jsonify(
            error="This username is already taken."
        ), 409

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
        chat_history="[]"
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


# --------------------------------------------------
# LOGIN
# --------------------------------------------------

@app.post("/api/login")
def login():

    data = request.get_json(silent=True) or {}

    username = str(
        data.get("username", "")
    ).strip().lower()

    password = str(data.get("password", ""))

    user = User.query.filter_by(
        username=username
    ).first()

    if (
        not user
        or not user.password_hash
        or not check_password_hash(
            user.password_hash, password
        )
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


# --------------------------------------------------
# KAWI AI CHAT AND IMAGE UPLOAD
# --------------------------------------------------

@app.post("/api/ai")
@login_required
def ai_chat():

    data = request.get_json(silent=True) or {}

    messages = data.get("messages", [])

    active_section_id = str(
        data.get("active_section_id", "")
    )[:60]

    image_data = data.get("image_data")

    if not isinstance(messages, list) or not messages:
        return jsonify(
            error="Write a message first."
        ), 400

    latest_user_message = None

    for item in reversed(messages):
        if (
            isinstance(item, dict)
            and item.get("role") == "user"
        ):
            latest_user_message = str(
                item.get("content", "")
            )[:4000]
            break

    if latest_user_message is None:
        return jsonify(
            error="Please send a message."
        ), 400

    # Validate an uploaded image.
    if image_data:

        if not isinstance(image_data, str):
            return jsonify(
                error="Invalid image."
            ), 400

        allowed_prefixes = (
            "data:image/jpeg;base64,",
            "data:image/png;base64,",
            "data:image/webp;base64,"
        )

        if not image_data.startswith(allowed_prefixes):
            return jsonify(
                error="Please upload a JPG, PNG or WEBP image."
            ), 400

        if len(image_data) > 3400000:
            return jsonify(
                error="That image is too large. Please choose a smaller image."
            ), 413

        try:
            encoded = image_data.split(",", 1)[1]
            base64.b64decode(encoded, validate=True)
        except Exception:
            return jsonify(
                error="The uploaded image could not be read."
            ), 400

    try:
        dashboard = clean_dashboard(
            json.loads(current_user.dashboard or "{}")
        )

        # Load the saved conversation so KAWI remembers
        # earlier instructions, including after a page reload.
        history = get_chat_history(current_user)

        user_message_for_history = latest_user_message

        if image_data:
            user_message_for_history += " [Image attached]"

        # Add the latest message to persistent history.
        history.append({
            "role": "user",
            "content": user_message_for_history
        })

        # Send the stored conversation to the AI.
        ai_messages = history[-60:]

        # Attach the actual image only to this request.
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

        # Save KAWI's reply as part of the conversation.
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

        app.logger.exception(
            "KAWI AI request failed"
        )

        return jsonify(
            error="KAWI couldn't complete that request. Please try again."
        ), 503


# --------------------------------------------------
# LOGOUT
# --------------------------------------------------

@app.post("/api/logout")
@login_required
def logout():

    logout_user()
    session.clear()

    return jsonify(
        message="Logged out."
    )


# --------------------------------------------------
# ERROR HANDLERS
# --------------------------------------------------

@app.errorhandler(413)
def request_too_large(_):
    return jsonify(
        error="That request is too large."
    ), 413


@app.errorhandler(404)
def not_found(_):

    if request.path.startswith("/api/"):
        return jsonify(
            error="Not found"
        ), 404

    return render_template("index.html"), 404


# --------------------------------------------------
# DATABASE INITIALIZATION AND SAFE MIGRATION
# --------------------------------------------------

with app.app_context():

    db.create_all()

    # Add chat_history to existing accounts without
    # deleting or recreating the existing database.
    columns = {
        column["name"]
        for column in inspect(db.engine).get_columns(
            User.__tablename__
        )
    }

    if "chat_history" not in columns:

        table_name = User.__tablename__

        with db.engine.begin() as connection:
            connection.execute(
                text(
                    f'ALTER TABLE "{table_name}" '
                    "ADD COLUMN chat_history TEXT "
                    "NOT NULL DEFAULT '[]'"
                )
            )


# --------------------------------------------------
# START
# --------------------------------------------------

if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
        debug=False
    )
