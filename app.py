"""METALYUM - Personel Giris-Cikis (attendance) server.
Flask + SQLite. Run:  python app.py adduser admin --role adm   then   python app.py
"""
import argparse, getpass, os, re, secrets, sqlite3, sys, tempfile, time
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import Flask, g, jsonify, request, send_file, send_from_directory, session
from werkzeug.security import check_password_hash, generate_password_hash

BASE = os.path.dirname(os.path.abspath(__file__))
INST = os.environ.get("ATT_INSTANCE", os.path.join(BASE, "instance"))
os.makedirs(INST, exist_ok=True)
DB_PATH = os.environ.get("ATT_DB", os.path.join(INST, "attendance.db"))
TZ = timezone(timedelta(hours=3))  # Turkey: UTC+3, no daylight saving

DEFAULT_CFG = {"start": "08:00", "tol": "10", "end": "18:00"}
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MIN_PW = 8

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT NOT NULL UNIQUE COLLATE NOCASE,
  pw TEXT NOT NULL,
  role TEXT NOT NULL CHECK(role IN ('adm','grd')),
  name TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS employees(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  title TEXT NOT NULL DEFAULT '',
  active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS records(
  day TEXT NOT NULL,
  emp INTEGER NOT NULL REFERENCES employees(id),
  tin TEXT NOT NULL,
  tout TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT '',
  by TEXT NOT NULL DEFAULT '',
  at TEXT NOT NULL DEFAULT '',
  PRIMARY KEY(day, emp)
);
CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS attempts(key TEXT NOT NULL, ts REAL NOT NULL);
"""


def now():
    return datetime.now(TZ)


def secret_key():
    env = os.environ.get("ATT_SECRET")
    if env:
        return env
    path = os.path.join(INST, "secret.key")
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(secrets.token_hex(32))
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    with open(path) as f:
        return f.read().strip()


app = Flask(__name__, static_folder=None)
app.config.update(
    SECRET_KEY=secret_key(),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("ATT_HTTPS", "0") == "1",
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),
    MAX_CONTENT_LENGTH=64 * 1024,
)


# ---------- db ----------
def connect():
    c = sqlite3.connect(DB_PATH, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("PRAGMA journal_mode=WAL")
    return c


def db():
    if "db" not in g:
        g.db = connect()
    return g.db


@app.teardown_appcontext
def close_db(_e):
    c = g.pop("db", None)
    if c is not None:
        c.close()


def init_db():
    c = connect()
    c.executescript(SCHEMA)
    cols = [r[1] for r in c.execute("PRAGMA table_info(employees)")]
    if "added_by" not in cols:
        c.execute("ALTER TABLE employees ADD COLUMN added_by TEXT NOT NULL DEFAULT ''")
    for k, v in DEFAULT_CFG.items():
        c.execute("INSERT OR IGNORE INTO settings(k,v) VALUES(?,?)", (k, v))
    c.commit()
    c.close()


def cfg():
    rows = db().execute("SELECT k,v FROM settings").fetchall()
    d = {r["k"]: r["v"] for r in rows}
    return {"start": d.get("start", "08:00"), "tol": int(d.get("tol", 10)), "end": d.get("end", "18:00")}


# ---------- helpers ----------
def err(msg, code=400):
    return jsonify({"error": msg}), code


def me():
    uid = session.get("uid")
    if not uid:
        return None
    return db().execute("SELECT id,username,role,name FROM users WHERE id=?", (uid,)).fetchone()


def auth(role=None):
    def deco(fn):
        @wraps(fn)
        def wrap(*a, **kw):
            u = me()
            if not u:
                return err("auth", 401)
            if role and u["role"] != role:
                return err("forbidden", 403)
            if request.method in ("POST", "PUT", "DELETE") and not request.is_json and request.content_length:
                return err("json", 415)
            g.user = u
            return fn(*a, **kw)
        return wrap
    return deco


def valid_day(s):
    if not isinstance(s, str) or not DATE_RE.match(s):
        return False
    try:
        datetime.strptime(s, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def mins(t):
    h, m = t.split(":")
    return int(h) * 60 + int(m)


def today():
    return now().strftime("%Y-%m-%d")


def hhmm():
    return now().strftime("%H:%M")


def emp_row(r):
    return {"id": r["id"], "name": r["name"], "title": r["title"], "active": bool(r["active"]),
            "by": r["added_by"] if "added_by" in r.keys() else ""}


def rec_row(r):
    return {"day": r["day"], "emp": r["emp"], "in": r["tin"], "out": r["tout"], "note": r["note"], "by": r["by"], "at": r["at"]}


def stamp():
    return g.user["username"], now().strftime("%Y-%m-%d %H:%M")


def check_day_access(day):
    if g.user["role"] == "grd" and day != today():
        return err("guard-today-only", 403)
    return None


# ---------- pages ----------
@app.get("/")
def index():
    r = send_from_directory(os.path.join(BASE, "static"), "index.html")
    r.headers["Cache-Control"] = "no-store"
    return r


PWA_FILES = {
    "manifest.webmanifest": "application/manifest+json",
    "icon-192.png": "image/png",
    "icon-512.png": "image/png",
    "icon-maskable-512.png": "image/png",
    "apple-touch-icon.png": "image/png",
}


@app.get("/<path:name>")
def pwa_file(name):
    if name not in PWA_FILES:
        return err("notfound", 404)
    r = send_from_directory(os.path.join(BASE, "static"), name, mimetype=PWA_FILES[name])
    r.headers["Cache-Control"] = "public, max-age=3600"
    return r


# ---------- auth ----------
@app.post("/api/login")
def login():
    d = request.get_json(silent=True) or {}
    username = str(d.get("username", "")).strip()
    password = str(d.get("password", ""))
    if not username or not password:
        return err("empty", 400)
    key = (request.remote_addr or "?") + "|" + username.lower()
    c = db()
    c.execute("DELETE FROM attempts WHERE ts<?", (time.time() - 600,))
    fails = c.execute("SELECT COUNT(*) n FROM attempts WHERE key=?", (key,)).fetchone()["n"]
    if fails >= 5:
        c.commit()
        return err("throttle", 429)
    u = c.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
    if not u or not check_password_hash(u["pw"], password):
        c.execute("INSERT INTO attempts(key,ts) VALUES(?,?)", (key, time.time()))
        c.commit()
        return err("bad", 401)
    c.execute("DELETE FROM attempts WHERE key=?", (key,))
    c.commit()
    session.clear()
    session["uid"] = u["id"]
    session.permanent = bool(d.get("remember"))
    return jsonify(ok=True)


@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify(ok=True)


@app.get("/api/bootstrap")
@auth()
def bootstrap():
    u = g.user
    emps = db().execute("SELECT * FROM employees ORDER BY name COLLATE NOCASE").fetchall()
    return jsonify(
        me={"username": u["username"], "role": u["role"], "name": u["name"] or u["username"]},
        emps=[emp_row(r) for r in emps],
        cfg=cfg(),
        today=today(),
        time=hhmm(),
        ms=int(time.time() * 1000),
    )


# ---------- records ----------
@app.get("/api/records")
@auth()
def records():
    a, b = request.args.get("from", ""), request.args.get("to", "")
    if not (valid_day(a) and valid_day(b)) or a > b:
        return err("range")
    if (datetime.strptime(b, "%Y-%m-%d") - datetime.strptime(a, "%Y-%m-%d")).days > 62:
        return err("range")
    rows = db().execute("SELECT * FROM records WHERE day BETWEEN ? AND ? ORDER BY day", (a, b)).fetchall()
    return jsonify(records=[rec_row(r) for r in rows])


def get_emp(eid):
    return db().execute("SELECT * FROM employees WHERE id=?", (eid,)).fetchone()


@app.post("/api/clock")
@auth()
def clock():
    d = request.get_json(silent=True) or {}
    action = d.get("action")
    e = get_emp(d.get("emp"))
    if not e or action not in ("in", "out"):
        return err("bad")
    day, t = today(), hhmm()
    by, at = stamp()
    c = db()
    r = c.execute("SELECT * FROM records WHERE day=? AND emp=?", (day, e["id"])).fetchone()
    if action == "in":
        if r:
            return err("exists", 409)
        c.execute("INSERT INTO records(day,emp,tin,by,at) VALUES(?,?,?,?,?)", (day, e["id"], t, by, at))
    else:
        if not r:
            return err("noin", 409)
        if mins(t) <= mins(r["tin"]):
            return err("early", 409)
        c.execute("UPDATE records SET tout=?,by=?,at=? WHERE day=? AND emp=?", (t, by, at, day, e["id"]))
    c.commit()
    r = c.execute("SELECT * FROM records WHERE day=? AND emp=?", (day, e["id"])).fetchone()
    return jsonify(record=rec_row(r))


@app.put("/api/records/<day>/<int:eid>")
@auth()
def put_record(day, eid):
    if not valid_day(day):
        return err("day")
    denied = check_day_access(day)
    if denied:
        return denied
    if not get_emp(eid):
        return err("emp", 404)
    d = request.get_json(silent=True) or {}
    tin, tout, note = str(d.get("in", "")), str(d.get("out", "")), str(d.get("note", ""))[:80]
    if not TIME_RE.match(tin):
        return err("needin")
    if tout and (not TIME_RE.match(tout) or mins(tout) <= mins(tin)):
        return err("range")
    if g.user["role"] == "grd" and (tin > hhmm() or (tout and tout > hhmm())):
        return err("future", 400)
    by, at = stamp()
    c = db()
    c.execute(
        "INSERT INTO records(day,emp,tin,tout,note,by,at) VALUES(?,?,?,?,?,?,?) "
        "ON CONFLICT(day,emp) DO UPDATE SET tin=excluded.tin,tout=excluded.tout,note=excluded.note,by=excluded.by,at=excluded.at",
        (day, eid, tin, tout, note, by, at),
    )
    c.commit()
    r = c.execute("SELECT * FROM records WHERE day=? AND emp=?", (day, eid)).fetchone()
    return jsonify(record=rec_row(r))


@app.delete("/api/records/<day>/<int:eid>")
@auth()
def del_record(day, eid):
    if not valid_day(day):
        return err("day")
    denied = check_day_access(day)
    if denied:
        return denied
    c = db()
    c.execute("DELETE FROM records WHERE day=? AND emp=?", (day, eid))
    c.commit()
    return jsonify(ok=True)


# ---------- employees / settings ----------
def emp_fields(d):
    name = str(d.get("name", "")).strip()[:50]
    title = str(d.get("title", "")).strip()[:40]
    return name, title


@app.post("/api/employees")
@auth()
def add_emp():
    # Both roles may ADD people. Guards cannot edit/remove (see PUT/DELETE below, admin only).
    name, title = emp_fields(request.get_json(silent=True) or {})
    if not name:
        return err("name")
    c = db()
    if c.execute("SELECT 1 FROM employees WHERE active=1 AND lower(name)=lower(?)", (name,)).fetchone():
        return err("dup", 409)
    by = g.user["username"] if g.user["role"] == "grd" else ""
    cur = c.execute("INSERT INTO employees(name,title,added_by) VALUES(?,?,?)", (name, title, by))
    c.commit()
    return jsonify(emp=emp_row(get_emp(cur.lastrowid)))


@app.put("/api/employees/<int:eid>")
@auth("adm")
def edit_emp(eid):
    if not get_emp(eid):
        return err("emp", 404)
    name, title = emp_fields(request.get_json(silent=True) or {})
    if not name:
        return err("name")
    c = db()
    c.execute("UPDATE employees SET name=?,title=? WHERE id=?", (name, title, eid))
    c.commit()
    return jsonify(emp=emp_row(get_emp(eid)))


@app.delete("/api/employees/<int:eid>")
@auth("adm")
def off_emp(eid):
    """Removing = deactivate. History is kept."""
    if not get_emp(eid):
        return err("emp", 404)
    c = db()
    c.execute("UPDATE employees SET active=0 WHERE id=?", (eid,))
    c.commit()
    return jsonify(ok=True)


@app.put("/api/settings")
@auth("adm")
def put_settings():
    d = request.get_json(silent=True) or {}
    start, end = str(d.get("start", "")), str(d.get("end", ""))
    try:
        tol = int(d.get("tol", 0))
    except (TypeError, ValueError):
        return err("tol")
    if not (TIME_RE.match(start) and TIME_RE.match(end)) or mins(end) <= mins(start) or not 0 <= tol <= 120:
        return err("bad")
    c = db()
    for k, v in (("start", start), ("end", end), ("tol", str(tol))):
        c.execute("INSERT INTO settings(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, v))
    c.commit()
    return jsonify(cfg=cfg())


# ---------- accounts ----------
@app.get("/api/users")
@auth("adm")
def users():
    rows = db().execute("SELECT id,username,role,name FROM users ORDER BY role,username").fetchall()
    return jsonify(users=[dict(r) for r in rows])


def set_pw(uid, new):
    c = db()
    c.execute("UPDATE users SET pw=? WHERE id=?", (generate_password_hash(new), uid))
    c.commit()


@app.post("/api/password")
@auth()
def change_own_pw():
    d = request.get_json(silent=True) or {}
    old, new = str(d.get("old", "")), str(d.get("new", ""))
    u = db().execute("SELECT * FROM users WHERE id=?", (g.user["id"],)).fetchone()
    if not check_password_hash(u["pw"], old):
        return err("old", 403)
    if len(new) < MIN_PW:
        return err("short")
    set_pw(u["id"], new)
    return jsonify(ok=True)


@app.post("/api/users/<int:uid>/password")
@auth("adm")
def reset_pw(uid):
    new = str((request.get_json(silent=True) or {}).get("new", ""))
    if len(new) < MIN_PW:
        return err("short")
    if not db().execute("SELECT 1 FROM users WHERE id=?", (uid,)).fetchone():
        return err("user", 404)
    set_pw(uid, new)
    return jsonify(ok=True)


# ---------- backup ----------
def make_backup(path):
    src = connect()
    dst = sqlite3.connect(path)
    src.backup(dst)
    dst.close()
    src.close()


@app.get("/api/backup")
@auth("adm")
def backup():
    fd, tmp = tempfile.mkstemp(suffix=".db", dir=INST)
    os.close(fd)
    make_backup(tmp)
    name = "attendance-" + now().strftime("%Y%m%d-%H%M") + ".db"
    resp = send_file(tmp, as_attachment=True, download_name=name, mimetype="application/octet-stream")
    resp.call_on_close(lambda: os.path.exists(tmp) and os.remove(tmp))
    return resp


init_db()


# ---------- CLI ----------
def cli():
    p = argparse.ArgumentParser(description="METALYUM attendance server")
    sub = p.add_subparsers(dest="cmd")
    a = sub.add_parser("adduser", help="create or reset a user")
    a.add_argument("username")
    a.add_argument("--role", choices=["adm", "grd"], required=True)
    a.add_argument("--name", default="")
    b = sub.add_parser("backup", help="write a database copy")
    b.add_argument("path", nargs="?", default=os.path.join(INST, "backup-" + now().strftime("%Y%m%d-%H%M") + ".db"))
    r = sub.add_parser("run", help="development server")
    r.add_argument("--host", default="127.0.0.1")
    r.add_argument("--port", type=int, default=5000)
    args = p.parse_args()
    if args.cmd == "adduser":
        pw = os.environ.get("ATT_NEWPW") or getpass.getpass("Password (min %d chars): " % MIN_PW)
        if len(pw) < MIN_PW:
            sys.exit("Password too short.")
        c = connect()
        c.execute(
            "INSERT INTO users(username,pw,role,name) VALUES(?,?,?,?) "
            "ON CONFLICT(username) DO UPDATE SET pw=excluded.pw,role=excluded.role,name=excluded.name",
            (args.username, generate_password_hash(pw), args.role, args.name or args.username),
        )
        c.commit()
        c.close()
        print("OK:", args.username, args.role)
    elif args.cmd == "backup":
        make_backup(args.path)
        print("Backup written:", args.path)
    else:
        app.run(host=getattr(args, "host", "127.0.0.1"), port=getattr(args, "port", 5000))


if __name__ == "__main__":
    cli()
