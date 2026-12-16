# -*- coding: utf-8 -*-
"""
النسخة المصلّحة (Hardened version) — نفس التطبيق بعد إغلاق الثغرتين
==================================================================
الإصلاحات:
  1) Prepared statements (parameterized queries) بدل دمج النصوص -> يقتل SQL Injection
  2) تشفير كلمات المرور بـ PBKDF2-SHA256 (werkzeug) بدل النص الصريح
  3) Output escaping (Jinja2 autoescape) بدل |safe  -> يقتل XSS
  4) Content-Security-Policy + هيدرز حماية إضافية
  5) Rate limiting بسيط على محاولات الدخول + سجل محاولات (audit log)

تشغيل:  python3 secure_app.py    ثم افتح  http://127.0.0.1:5002
"""
import os
import time
import sqlite3
import datetime
from collections import defaultdict, deque

from flask import Flask, request, redirect, session, url_for, render_template, make_response
from werkzeug.security import generate_password_hash, check_password_hash

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "secure.db")

app = Flask(__name__, template_folder="templates", static_folder="static")
app.secret_key = os.urandom(32)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
)

MAX_ATTEMPTS = 5          # أقصى عدد محاولات
WINDOW_SECONDS = 60       # في خلال دقيقة
attempts = defaultdict(deque)


def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    con = db()
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY,
            username TEXT UNIQUE,
            password_hash TEXT,      -- PBKDF2-SHA256
            role TEXT
        );
        CREATE TABLE IF NOT EXISTS comments(
            id INTEGER PRIMARY KEY,
            author TEXT,
            body TEXT,
            created_at TEXT
        );
        CREATE TABLE IF NOT EXISTS login_attempts(
            id INTEGER PRIMARY KEY,
            ts TEXT,
            ip TEXT,
            username TEXT,
            result TEXT
        );
        """
    )
    if con.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        con.executemany(
            "INSERT INTO users(username, password_hash, role) VALUES (?,?,?)",
            [
                ("admin", generate_password_hash("P@ssw0rd123", method="pbkdf2:sha256"), "admin"),
                ("ahmed", generate_password_hash("123456", method="pbkdf2:sha256"), "student"),
            ],
        )
    if con.execute("SELECT COUNT(*) FROM comments").fetchone()[0] == 0:
        con.execute(
            "INSERT INTO comments(author, body, created_at) VALUES (?,?,?)",
            ("guest", "أهلاً بيكم في MiniBlog — سيب تعليقك.", datetime.datetime.now().strftime("%Y-%m-%d %H:%M")),
        )
    con.commit()
    con.close()


def log_attempt(ip, username, result):
    con = db()
    con.execute(
        "INSERT INTO login_attempts(ts, ip, username, result) VALUES (?,?,?,?)",
        (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), ip, username, result),
    )
    con.commit()
    con.close()


def too_many_attempts(ip):
    now = time.time()
    q = attempts[ip]
    while q and now - q[0] > WINDOW_SECONDS:
        q.popleft()
    return len(q) >= MAX_ATTEMPTS


@app.after_request
def security_headers(resp):
    # منع تنفيذ أي سكربت مش من نفس الموقع (خط دفاع تاني ضد XSS)
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
    )
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    return resp


@app.route("/")
def home():
    con = db()
    comments = con.execute("SELECT id, author, body, created_at FROM comments ORDER BY id DESC").fetchall()
    con.close()
    return render_template("secure/home.html", comments=comments, user=session.get("username"))


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        ip = request.remote_addr or "unknown"

        if too_many_attempts(ip):
            log_attempt(ip, username, "blocked (rate limit)")
            return render_template("secure/login.html", error="محاولات كتير في وقت قصير. استنى دقيقة وحاول تاني."), 429

        # ===== الإصلاح 1: Prepared statement =====
        # المدخلات بتروح كـ parameters، مش جزء من نص الاستعلام
        con = db()
        row = con.execute(
            "SELECT id, username, role, password_hash FROM users WHERE username = ?", (username,)
        ).fetchone()
        con.close()

        ok = False
        if row is not None:
            # ===== الإصلاح 2: مقارنة hash مش نص صريح =====
            ok = check_password_hash(row["password_hash"], password)

        if ok:
            attempts[ip].clear()
            log_attempt(ip, username, "success")
            session.clear()
            session["username"] = row["username"]
            session["role"] = row["role"]
            return redirect(url_for("home"))

        attempts[ip].append(time.time())
        log_attempt(ip, username, "failed")
        error = "اسم المستخدم أو كلمة المرور غير صحيحة"   # رسالة عامة: مفيش user enumeration

    return render_template("secure/login.html", error=error)


@app.route("/comment", methods=["POST"])
def add_comment():
    author = request.form.get("author") or "guest"
    body = request.form.get("body", "")
    con = db()
    con.execute(
        "INSERT INTO comments(author, body, created_at) VALUES (?,?,?)",
        (author, body, datetime.datetime.now().strftime("%Y-%m-%d %H:%M")),
    )
    con.commit()
    con.close()
    return redirect(url_for("home"))


@app.route("/audit")
def audit():
    con = db()
    rows = con.execute("SELECT ts, ip, username, result FROM login_attempts ORDER BY id DESC LIMIT 12").fetchall()
    con.close()
    return render_template("secure/audit.html", rows=rows)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))


if __name__ == "__main__":
    init_db()
    app.run(host="127.0.0.1", port=5002, debug=False)
