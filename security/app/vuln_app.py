# -*- coding: utf-8 -*-
"""
النسخة المصابة (Vulnerable version) — مشروع مادة Information Security
=====================================================================
الغرض تعليمي فقط: التطبيق ده فيه ثغرتين مقصودتين:
  1) SQL Injection في فورم تسجيل الدخول (بناء الاستعلام بـ string concatenation)
  2) Stored XSS في صفحة التعليقات (المخرجات بتتعرض خام بدون escaping)

تشغيل:  python3 vuln_app.py     ثم افتح  http://127.0.0.1:5001
ممنوع تشغيله على سيرفر عام أو شبكة مفتوحة.
"""
import os
import sqlite3
import datetime

from flask import Flask, request, redirect, session, url_for, render_template

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "vuln.db")

app = Flask(__name__, template_folder="templates", static_folder="static")
app.secret_key = "dev-secret-not-for-production"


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
            username TEXT,
            password TEXT,          -- نص صريح (plaintext) — غلطة مقصودة
            role TEXT
        );
        CREATE TABLE IF NOT EXISTS comments(
            id INTEGER PRIMARY KEY,
            author TEXT,
            body TEXT,
            created_at TEXT
        );
        """
    )
    if con.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        con.executemany(
            "INSERT INTO users(username, password, role) VALUES (?,?,?)",
            [
                ("admin", "P@ssw0rd123", "admin"),
                ("ahmed", "123456", "student"),
            ],
        )
    if con.execute("SELECT COUNT(*) FROM comments").fetchone()[0] == 0:
        con.execute(
            "INSERT INTO comments(author, body, created_at) VALUES (?,?,?)",
            ("guest", "أهلاً بيكم في MiniBlog — سيب تعليقك.", datetime.datetime.now().strftime("%Y-%m-%d %H:%M")),
        )
    con.commit()
    con.close()


@app.route("/")
def home():
    con = db()
    comments = con.execute("SELECT id, author, body, created_at FROM comments ORDER BY id DESC").fetchall()
    con.close()
    return render_template(
        "vuln/home.html",
        comments=comments,
        user=session.get("username"),
        role=session.get("role"),
    )


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    executed = None
    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")

        # ===== الثغرة رقم 1: SQL Injection =====
        # الاستعلام بيتبني بدمج مدخلات المستخدم مباشرة داخل نص الـ SQL
        query = "SELECT id, username, role FROM users WHERE username = '%s' AND password = '%s'" % (username, password)
        executed = query

        con = db()
        try:
            row = con.execute(query).fetchone()
        except sqlite3.Error as exc:
            con.close()
            return render_template("vuln/login.html", error="SQL error: %s" % exc, last_query=executed)
        con.close()

        if row:
            session["username"] = row["username"]
            session["role"] = row["role"]
            resp = redirect(url_for("home"))
            # كوكي بدون HttpOnly عن قصد، علشان XSS يقدر يقرأها في العرض العملي
            resp.set_cookie("remember_me", "%s|%s" % (row["username"], row["role"]), httponly=False)
            return resp
        error = "اسم المستخدم أو كلمة المرور غير صحيحة"
    return render_template("vuln/login.html", error=error, last_query=executed)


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


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))


if __name__ == "__main__":
    init_db()
    app.run(host="127.0.0.1", port=5001, debug=False)
