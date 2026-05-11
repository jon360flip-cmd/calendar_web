import os
import sqlite3
from datetime import datetime
from functools import wraps

from flask import Flask, jsonify, redirect, render_template, request, session, url_for

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-key-change-me")

CALENDAR_PASSWORD = os.environ.get("CALENDAR_PASSWORD", "ok")
DATABASE_URL = os.environ.get("DATABASE_URL")  # set this on Render for persistent storage
DATABASE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "notes.db")


# ---------------------------------------------------------------------------
# Database helpers — supports SQLite (local) and PostgreSQL (production)
# ---------------------------------------------------------------------------

def _sqlite_conn():
    conn = sqlite3.connect(DATABASE_FILE)
    conn.row_factory = sqlite3.Row
    return conn


def _pg_conn():
    import psycopg2
    import psycopg2.extras
    conn = psycopg2.connect(DATABASE_URL)
    return conn


def init_db():
    ddl = """
        CREATE TABLE IF NOT EXISTS notes (
            date_key  TEXT PRIMARY KEY,
            content   TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """
    if DATABASE_URL:
        conn = _pg_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(ddl)
            conn.commit()
        finally:
            conn.close()
    else:
        conn = _sqlite_conn()
        try:
            conn.execute(ddl)
            conn.commit()
        finally:
            conn.close()


def fetch_all_notes():
    if DATABASE_URL:
        import psycopg2.extras
        conn = _pg_conn()
        try:
            with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute("SELECT date_key, content, updated_at FROM notes")
                return [dict(r) for r in cur.fetchall()]
        finally:
            conn.close()
    else:
        conn = _sqlite_conn()
        try:
            return [dict(r) for r in conn.execute(
                "SELECT date_key, content, updated_at FROM notes"
            ).fetchall()]
        finally:
            conn.close()


def upsert_note(date_key, content, updated_at):
    if DATABASE_URL:
        conn = _pg_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO notes (date_key, content, updated_at)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (date_key) DO UPDATE
                        SET content = EXCLUDED.content,
                            updated_at = EXCLUDED.updated_at
                    """,
                    (date_key, content, updated_at),
                )
            conn.commit()
        finally:
            conn.close()
    else:
        conn = _sqlite_conn()
        try:
            conn.execute(
                "INSERT OR REPLACE INTO notes (date_key, content, updated_at) VALUES (?, ?, ?)",
                (date_key, content, updated_at),
            )
            conn.commit()
        finally:
            conn.close()


def delete_note(date_key):
    if DATABASE_URL:
        conn = _pg_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM notes WHERE date_key = %s", (date_key,))
            conn.commit()
        finally:
            conn.close()
    else:
        conn = _sqlite_conn()
        try:
            conn.execute("DELETE FROM notes WHERE date_key = ?", (date_key,))
            conn.commit()
        finally:
            conn.close()


init_db()


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

def require_auth(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("authenticated"):
            if request.is_json:
                return jsonify({"error": "Unauthorized"}), 401
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        if request.form.get("password") == CALENDAR_PASSWORD:
            session["authenticated"] = True
            return redirect(url_for("index"))
        error = "Incorrect password. Try again."
    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/")
@require_auth
def index():
    return render_template("index.html")


@app.route("/api/notes", methods=["GET"])
@require_auth
def api_get_notes():
    rows = fetch_all_notes()
    notes = {r["date_key"]: {"content": r["content"], "updated_at": r["updated_at"]} for r in rows}
    return jsonify(notes)


@app.route("/api/notes", methods=["POST"])
@require_auth
def api_save_note():
    data = request.get_json(silent=True) or {}
    date_key = str(data.get("date_key", "")).strip()
    content = str(data.get("content", "")).strip()

    if not date_key:
        return jsonify({"error": "date_key is required"}), 400

    if content:
        upsert_note(date_key, content, datetime.utcnow().isoformat())
    else:
        delete_note(date_key)

    return jsonify({"ok": True})


@app.route("/api/notes/<date_key>", methods=["DELETE"])
@require_auth
def api_delete_note(date_key):
    delete_note(date_key)
    return jsonify({"ok": True})


if __name__ == "__main__":
    app.run(debug=True)
