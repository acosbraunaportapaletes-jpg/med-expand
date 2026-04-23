import os
import sqlite3
from datetime import datetime
from functools import wraps

from flask import (
    Flask, render_template, request, redirect, url_for,
    session, flash, g, jsonify
)
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-key-change-me")
DATABASE = os.environ.get("DATABASE_URL", "medexpand.db")

# ── DB helpers ──────────────────────────────────────────────────────────

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA journal_mode=WAL")
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db


@app.teardown_appcontext
def close_db(exc):
    db = g.pop("db", None)
    if db:
        db.close()


def init_db():
    db = sqlite3.connect(DATABASE)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        clinic_name TEXT NOT NULL DEFAULT '',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS clinic_profile (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES users(id),
        avg_ticket REAL DEFAULT 0,
        fixed_costs REAL DEFAULT 0,
        new_doctor_salary REAL DEFAULT 0,
        work_days TEXT DEFAULT 'seg,ter,qua,qui,sex',
        surgery_day TEXT DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS schedule_slots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES users(id),
        doctor_name TEXT NOT NULL,
        weekday INTEGER NOT NULL,
        start_time TEXT NOT NULL,
        end_time TEXT NOT NULL,
        slot_type TEXT NOT NULL DEFAULT 'clinic'
    );
    CREATE TABLE IF NOT EXISTS checklist_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES users(id),
        category TEXT NOT NULL,
        item_text TEXT NOT NULL,
        is_done INTEGER DEFAULT 0,
        done_at TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS monthly_records (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES users(id),
        month TEXT NOT NULL,
        doctor_name TEXT NOT NULL,
        appointments INTEGER DEFAULT 0,
        revenue REAL DEFAULT 0
    );
    """)
    db.close()


# ── Auth helpers ────────────────────────────────────────────────────────

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            flash("Faça login para continuar.", "warning")
            return redirect(url_for("landing"))
        return f(*args, **kwargs)
    return decorated


def current_user_id():
    return session.get("user_id")


# ── Default checklist seed ──────────────────────────────────────────────

DEFAULT_CHECKLIST = [
    ("Jurídico", "Definir modelo societário (LTDA, sociedade simples, etc.)"),
    ("Jurídico", "Redigir contrato de associação/parceria"),
    ("Jurídico", "Registrar alteração contratual na Junta Comercial"),
    ("Jurídico", "Atualizar alvará e licenças sanitárias"),
    ("RH", "Definir remuneração (fixo, % ou misto)"),
    ("RH", "Estabelecer período de experiência/avaliação"),
    ("RH", "Criar política de férias e cobertura mútua"),
    ("Agenda", "Mapear horários de pico e demanda reprimida"),
    ("Agenda", "Montar grade semanal otimizada para 2 médicos"),
    ("Agenda", "Definir protocolo de encaixe e emergências"),
    ("Financeiro", "Calcular break-even do novo médico"),
    ("Financeiro", "Abrir conta PJ conjunta ou definir split"),
    ("Financeiro", "Definir meta mensal de atendimentos por médico"),
    ("Financeiro", "Contratar/atualizar software de gestão financeira"),
]


def seed_checklist(db, user_id):
    existing = db.execute(
        "SELECT COUNT(*) as c FROM checklist_items WHERE user_id=?", (user_id,)
    ).fetchone()["c"]
    if existing == 0:
        for cat, txt in DEFAULT_CHECKLIST:
            db.execute(
                "INSERT INTO checklist_items (user_id, category, item_text) VALUES (?,?,?)",
                (user_id, cat, txt),
            )
        db.commit()


# ── Routes: Landing / Auth ──────────────────────────────────────────────

@app.route("/")
def landing():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    return render_template("index.html")


@app.route("/register", methods=["POST"])
def register():
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    clinic_name = request.form.get("clinic_name", "").strip()

    if not email or not password:
        flash("Email e senha são obrigatórios.", "error")
        return redirect(url_for("landing"))

    db = get_db()
    if db.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone():
        flash("Email já cadastrado.", "error")
        return redirect(url_for("landing"))

    pw_hash = generate_password_hash(password)
    cur = db.execute(
        "INSERT INTO users (email, password_hash, clinic_name) VALUES (?,?,?)",
        (email, pw_hash, clinic_name),
    )
    db.commit()
    user_id = cur.lastrowid

    db.execute("INSERT INTO clinic_profile (user_id) VALUES (?)", (user_id,))
    db.commit()
    seed_checklist(db, user_id)

    session["user_id"] = user_id
    session["clinic_name"] = clinic_name or email
    flash("Conta criada com sucesso!", "success")
    return redirect(url_for("dashboard"))


@app.route("/login", methods=["POST"])
def login():
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()

    if not user or not check_password_hash(user["password_hash"], password):
        flash("Email ou senha inválidos.", "error")
        return redirect(url_for("landing"))

    session["user_id"] = user["id"]
    session["clinic_name"] = user["clinic_name"] or email
    return redirect(url_for("dashboard"))


@app.route("/logout")
def logout():
    session.clear()
    flash("Sessão encerrada.", "info")
    return redirect(url_for("landing"))


# ── Routes: Dashboard ───────────────────────────────────────────────────

@app.route("/dashboard")
@login_required
def dashboard():
    db = get_db()
    uid = current_user_id()
    profile = db.execute("SELECT * FROM clinic_profile WHERE user_id=?", (uid,)).fetchone()

    # checklist progress
    total = db.execute("SELECT COUNT(*) as c FROM checklist_items WHERE user_id=?", (uid,)).fetchone()["c"]
    done = db.execute("SELECT COUNT(*) as c FROM checklist_items WHERE user_id=? AND is_done=1", (uid,)).fetchone()["c"]
    progress = int((done / total * 100) if total else 0)

    # current month records
    now = datetime.now()
    month_str = now.strftime("%Y-%m")
    records = db.execute(
        "SELECT doctor_name, SUM(appointments) as total_appts, SUM(revenue) as total_rev "
        "FROM monthly_records WHERE user_id=? AND month=? GROUP BY doctor_name",
        (uid, month_str),
    ).fetchall()

    total_rev = sum(r["total_rev"] for r in records) if records else 0
    total_appts = sum(r["total_appts"] for r in records) if records else 0

    # ROI projection
    roi_info = None
    if profile and profile["new_doctor_salary"] and profile["avg_ticket"]:
        salary = profile["new_doctor_salary"]
        ticket = profile["avg_ticket"]
        breakeven_appts = salary / ticket if ticket else 0
        assoc_appts = 0
        for r in records:
            if r["doctor_name"] != "Titular":
                assoc_appts += r["total_appts"]
        roi_info = {
            "breakeven": int(breakeven_appts),
            "current": assoc_appts,
            "pct": int((assoc_appts / breakeven_appts * 100) if breakeven_appts else 0),
        }

    return render_template(
        "dashboard.html",
        profile=profile,
        progress=progress,
        done=done,
        total=total,
        records=records,
        total_rev=total_rev,
        total_appts=total_appts,
        roi_info=roi_info,
        month_str=month_str,
    )


# ── Routes: Break-even ──────────────────────────────────────────────────

@app.route("/breakeven")
@login_required
def breakeven_form():
    db = get_db()
    profile = db.execute(
        "SELECT * FROM clinic_profile WHERE user_id=?", (current_user_id(),)
    ).fetchone()
    return render_template("breakeven.html", profile=profile)


@app.route("/breakeven/calc", methods=["POST"])
@login_required
def breakeven_calc():
    salary = float(request.form.get("salary", 0))
    fixed_costs = float(request.form.get("fixed_costs", 0))
    avg_ticket = float(request.form.get("avg_ticket", 0))

    db = get_db()
    uid = current_user_id()
    db.execute(
        "UPDATE clinic_profile SET new_doctor_salary=?, fixed_costs=?, avg_ticket=? WHERE user_id=?",
        (salary, fixed_costs, avg_ticket, uid),
    )
    db.commit()

    if avg_ticket <= 0:
        return "<div class='p-4 bg-red-900/50 rounded text-red-300'>Ticket médio deve ser maior que zero.</div>"

    total_cost = salary + fixed_costs
    breakeven = total_cost / avg_ticket
    margin_per = avg_ticket - (total_cost / max(breakeven, 1))

    return render_template(
        "partials/breakeven_result.html",
        salary=salary,
        fixed_costs=fixed_costs,
        avg_ticket=avg_ticket,
        total_cost=total_cost,
        breakeven=breakeven,
        margin_per=margin_per,
    )


# ── Routes: Schedule ────────────────────────────────────────────────────

WEEKDAYS = ["Seg", "Ter", "Qua", "Qui", "Sex"]

@app.route("/schedule")
@login_required
def schedule_view():
    db = get_db()
    uid = current_user_id()
    slots = db.execute(
        "SELECT * FROM schedule_slots WHERE user_id=? ORDER BY weekday, start_time",
        (uid,),
    ).fetchall()
    return render_template("schedule.html", slots=slots, weekdays=WEEKDAYS)


@app.route("/schedule/slots", methods=["POST"])
@login_required
def schedule_upsert():
    db = get_db()
    uid = current_user_id()
    slot_id = request.form.get("slot_id")
    doctor = request.form.get("doctor_name", "").strip()
    weekday = int(request.form.get("weekday", 0))
    start = request.form.get("start_time", "")
    end = request.form.get("end_time", "")
    stype = request.form.get("slot_type", "clinic")

    if not doctor or not start or not end:
        return "<div class='text-red-400 p-2'>Preencha todos os campos.</div>"

    if slot_id:
        db.execute(
            "UPDATE schedule_slots SET doctor_name=?, weekday=?, start_time=?, end_time=?, slot_type=? WHERE id=? AND user_id=?",
            (doctor, weekday, start, end, stype, slot_id, uid),
        )
    else:
        db.execute(
            "INSERT INTO schedule_slots (user_id, doctor_name, weekday, start_time, end_time, slot_type) VALUES (?,?,?,?,?,?)",
            (uid, doctor, weekday, start, end, stype),
        )
    db.commit()

    slots = db.execute(
        "SELECT * FROM schedule_slots WHERE user_id=? ORDER BY weekday, start_time",
        (uid,),
    ).fetchall()
    return render_template("partials/schedule_grid.html", slots=slots, weekdays=WEEKDAYS)


@app.route("/schedule/slots/delete", methods=["POST"])
@login_required
def schedule_delete():
    db = get_db()
    uid = current_user_id()
    slot_id = request.form.get("slot_id")
    if slot_id:
        db.execute("DELETE FROM schedule_slots WHERE id=? AND user_id=?", (slot_id, uid))
        db.commit()
    slots = db.execute(
        "SELECT * FROM schedule_slots WHERE user_id=? ORDER BY weekday, start_time",
        (uid,),
    ).fetchall()
    return render_template("partials/schedule_grid.html", slots=slots, weekdays=WEEKDAYS)


# ── Routes: Checklist ───────────────────────────────────────────────────

@app.route("/checklist")
@login_required
def checklist_view():
    db = get_db()
    uid = current_user_id()
    seed_checklist(db, uid)
    items = db.execute(
        "SELECT * FROM checklist_items WHERE user_id=? ORDER BY category, id",
        (uid,),
    ).fetchall()

    categories = {}
    for item in items:
        cat = item["category"]
        if cat not in categories:
            categories[cat] = []
        categories[cat].append(item)

    total = len(items)
    done = sum(1 for i in items if i["is_done"])
    progress = int((done / total * 100) if total else 0)

    return render_template(
        "checklist.html", categories=categories, progress=progress, done=done, total=total
    )


@app.route("/checklist/toggle", methods=["POST"])
@login_required
def checklist_toggle():
    db = get_db()
    uid = current_user_id()
    item_id = request.form.get("item_id")

    item = db.execute(
        "SELECT * FROM checklist_items WHERE id=? AND user_id=?", (item_id, uid)
    ).fetchone()
    if not item:
        return "", 404

    new_state = 0 if item["is_done"] else 1
    done_at = datetime.now().isoformat() if new_state else None
    db.execute(
        "UPDATE checklist_items SET is_done=?, done_at=? WHERE id=?",
        (new_state, done_at, item_id),
    )
    db.commit()

    items = db.execute(
        "SELECT * FROM checklist_items WHERE user_id=? ORDER BY category, id",
        (uid,),
    ).fetchall()
    categories = {}
    for i in items:
        cat = i["category"]
        if cat not in categories:
            categories[cat] = []
        categories[cat].append(i)

    total = len(items)
    done = sum(1 for i in items if i["is_done"])
    progress = int((done / total * 100) if total else 0)

    return render_template(
        "partials/checklist_list.html", categories=categories, progress=progress, done=done, total=total
    )


# ── Routes: Monthly Records ─────────────────────────────────────────────

@app.route("/records", methods=["POST"])
@login_required
def records_save():
    db = get_db()
    uid = current_user_id()
    month = request.form.get("month", datetime.now().strftime("%Y-%m"))
    doctor = request.form.get("doctor_name", "").strip()
    appts = int(request.form.get("appointments", 0))
    revenue = float(request.form.get("revenue", 0))

    if not doctor:
        return "<div class='text-red-400 p-2'>Informe o nome do médico.</div>"

    existing = db.execute(
        "SELECT id FROM monthly_records WHERE user_id=? AND month=? AND doctor_name=?",
        (uid, month, doctor),
    ).fetchone()

    if existing:
        db.execute(
            "UPDATE monthly_records SET appointments=?, revenue=? WHERE id=?",
            (appts, revenue, existing["id"]),
        )
    else:
        db.execute(
            "INSERT INTO monthly_records (user_id, month, doctor_name, appointments, revenue) VALUES (?,?,?,?,?)",
            (uid, month, doctor, appts, revenue),
        )
    db.commit()

    flash("Registro salvo!", "success")
    return redirect(url_for("dashboard"))


# ── Startup ──────────────────────────────────────────────────────────────

init_db()

if __name__ == "__main__":
    app.run(debug=True, port=5000)
