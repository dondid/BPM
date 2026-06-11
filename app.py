from flask import (Flask, render_template, request, redirect, url_for,
                   session, flash, jsonify, send_file, abort)
from functools import wraps
from datetime import datetime, timezone
import io, json
import db
import engine as eng
import sqlite3

ecm     = db
inv_eng = eng

app = Flask(__name__)
app.secret_key = "bpm-secret-key-2024-ultra-secure"
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024  # 16 MB max upload

# ─────────────────────────────────────────────
# Placeholder-uri specifice per proces
# ─────────────────────────────────────────────

PROCESS_TITLE_PLACEHOLDERS = {
    "Cerere de Concediu":
        "Concediu Ion Popescu - Iulie 2024",
    "Cerere de Concediu - Resurse Umane":
        "Concediu Ion Popescu - Iulie 2024",
    "Onboarding Angajat Nou":
        "Onboarding Ana Ionescu - Dept. Marketing",
    "Evaluare Performanță":
        "Evaluare Q2 2024 - Ion Popescu",
    "Cerere Formare Profesională":
        "Curs Python - Ion Popescu - Oct 2024",
    "Aprobare Achiziție":
        "Achiziție laptop Dell XPS - Dept. IT",
    "Aprobare Achiziție - Financiar":
        "Achiziție imprimantă A3 - Dept. Marketing",
    "Aprobare Buget":
        "Buget Campanie Marketing Q3 2024",
    "Raport de Cheltuieli":
        "Cheltuieli deplasare Cluj - Aug 2024",
    "Comandă Furnizor":
        "Comandă consumabile birou - Sept 2024",
    "Cerere Acces Sistem":
        "Acces ERP - Ana Ionescu - Dept. Vânzări",
    "Incident IT":
        "Incident VPN - Imposibil de conectat - 08.05.2024",
    "Schimbare Infrastructură":
        "Upgrade server web prod - Mai 2024",
    "Aprobare Contract":
        "Contract prestări servicii - Firma ABC SRL",
    "Verificare Conformitate":
        "Audit GDPR - Dept. Marketing - Q2 2024",
}


def _get_title_placeholder(process):
    process_name = process["name"] or ""
    try:
        process_category = process["category"] or ""
    except (IndexError, KeyError):
        process_category = ""

    placeholder = PROCESS_TITLE_PLACEHOLDERS.get(process_name)
    if placeholder:
        return placeholder

    category_defaults = {
        "Resurse Umane":  f"Cerere {process_name} - {datetime.now().strftime('%B %Y')}",
        "Financiar":      f"{process_name} - {datetime.now().strftime('%B %Y')}",
        "IT":             f"[IT] {process_name} - {datetime.now().strftime('%d.%m.%Y')}",
        "Achiziții":      f"Achiziție - {process_name} - {datetime.now().strftime('%B %Y')}",
        "Juridic":        f"Contract/Document - {process_name}",
    }
    placeholder = category_defaults.get(process_category)
    if placeholder:
        return placeholder

    return f"Instanță {process_name} - {datetime.now().strftime('%B %Y')}"


# ─────────────────────────────────────────────
# Auth Decorators
# ─────────────────────────────────────────────

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            flash("Trebuie să te autentifici pentru a accesa această pagină.", "warning")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated

def role_required(*roles):
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if "user_id" not in session:
                return redirect(url_for("login"))
            if session.get("role") not in roles:
                flash("Nu ai permisiunile necesare pentru această acțiune.", "danger")
                return redirect(url_for("dashboard"))
            return f(*args, **kwargs)
        return decorated
    return decorator

def get_current_user():
    if "user_id" in session:
        return db.get_user_by_id(session["user_id"])
    return None

# ─────────────────────────────────────────────
# Auth Routes
# ─────────────────────────────────────────────

@app.route("/")
def index():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))

@app.route("/login", methods=["GET", "POST"])
def login():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = db.get_user_by_username(username)
        if user and db.verify_password(password, user["password_hash"]):
            if not user["is_active"]:
                flash("Contul tău este dezactivat. Contactează administratorul.", "danger")
                return render_template("login.html")
            session["user_id"]   = user["id"]
            session["username"]  = user["username"]
            session["full_name"] = user["full_name"]
            session["role"]      = user["role"]
            db.log_action(user["id"], user["username"], "Autentificare în sistem")
            flash(f"Bun venit, {user['full_name']}! 👋", "success")
            return redirect(url_for("dashboard"))
        flash("Utilizator sau parolă incorectă.", "danger")
    return render_template("login.html")

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username   = request.form.get("username", "").strip()
        email      = request.form.get("email", "").strip()
        password   = request.form.get("password", "")
        full_name  = request.form.get("full_name", "").strip()
        department = request.form.get("department", "").strip()
        if not all([username, email, password, full_name]):
            flash("Completați toate câmpurile obligatorii.", "danger")
            return render_template("register.html")
        try:
            db.create_user(username, email, password, full_name, department)
            flash("Cont creat cu succes! Acum te poți autentifica.", "success")
            return redirect(url_for("login"))
        except Exception as e:
            print(f"Eroare la înregistrare: {e}")
            flash("Utilizatorul sau emailul există deja.", "danger")
    return render_template("register.html")

@app.route("/logout")
def logout():
    if "user_id" in session:
        db.log_action(session["user_id"], session["username"], "Deconectare din sistem")
    session.clear()
    flash("Te-ai deconectat cu succes.", "info")
    return redirect(url_for("login"))

# ─────────────────────────────────────────────
# Dashboard
# ─────────────────────────────────────────────

@app.route("/dashboard")
@login_required
def dashboard():
    stats            = db.get_stats()
    pending_tasks    = db.get_my_tasks(session["user_id"], status="pending")
    recent_instances = db.get_instances(status=None)[:5]
    my_instances     = db.get_instances(user_id=session["user_id"])[:5]

    all_my  = db.get_my_tasks(session["user_id"])
    overdue = [t for t in all_my
               if t["due_date"]
               and t["due_date"] < datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
               and t["status"] not in ("completed", "rejected")]

    inv_stats         = db.get_invoice_stats()
    awaiting_invoices = db.get_invoices_awaiting_me(session["user_id"], session["role"])
    my_invoices       = db.get_all_invoices(submitted_by=session["user_id"])[:5]

    return render_template("dashboard.html",
        stats=stats,
        my_tasks=pending_tasks,
        recent_instances=recent_instances,
        my_instances=my_instances,
        overdue_count=len(overdue),
        eng=eng,
        inv_stats=inv_stats,
        awaiting_invoices=awaiting_invoices,
        my_invoices=my_invoices,
        inv_eng=inv_eng,
    )

# ─────────────────────────────────────────────
# Processes
# ─────────────────────────────────────────────

@app.route("/processes")
@login_required
def processes():
    all_proc = db.get_all_processes()
    return render_template("processes.html", processes=all_proc, eng=eng)

@app.route("/processes/new", methods=["GET", "POST"])
@login_required
@role_required("admin", "manager")
def new_process():
    if request.method == "POST":
        name        = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        category    = request.form.get("category", "General").strip()
        if not name:
            flash("Numele procesului este obligatoriu.", "danger")
            return render_template("process_form.html", process=None, steps=[], users=db.get_all_users())
        proc_id = db.create_process(name, description, category, session["user_id"])
        db.log_action(session["user_id"], session["username"], "Creare proces nou", "process", proc_id, name)
        flash("Procesul a fost creat. Adaugă etapele acum.", "success")
        return redirect(url_for("edit_process", process_id=proc_id))
    return render_template("process_form.html", process=None, steps=[], users=db.get_all_users())

@app.route("/processes/<int:process_id>/edit", methods=["GET", "POST"])
@login_required
@role_required("admin", "manager")
def edit_process(process_id):
    process = db.get_process(process_id)
    if not process:
        abort(404)
    if request.method == "POST":
        action = request.form.get("action")
        if action == "update_process":
            name        = request.form.get("name", "").strip()
            description = request.form.get("description", "").strip()
            category    = request.form.get("category", "General").strip()
            status      = request.form.get("status", "draft")
            db.update_process(process_id, name, description, category, status)
            db.log_action(session["user_id"], session["username"], "Actualizare proces", "process", process_id, name)
            flash("Procesul a fost actualizat.", "success")
        elif action == "add_step":
            step_name        = request.form.get("step_name", "").strip()
            step_desc        = request.form.get("step_desc", "").strip()
            assigned_role    = request.form.get("assigned_role", "employee")
            assigned_user_id = request.form.get("assigned_user_id") or None
            due_days         = int(request.form.get("due_days", 3))
            is_approval      = 1 if request.form.get("is_approval") else 0
            requires_document= 1 if request.form.get("requires_document") else 0
            steps = db.get_steps(process_id)
            db.add_step(process_id, step_name, step_desc, len(steps) + 1,
                       assigned_role, assigned_user_id, due_days, is_approval, requires_document)
            flash(f"Etapa '{step_name}' a fost adăugată.", "success")
        elif action == "delete_step":
            step_id = int(request.form.get("step_id"))
            db.delete_step(step_id)
            remaining = db.get_steps(process_id)
            with db.get_db() as conn:
                for i, s in enumerate(remaining, 1):
                    conn.execute("UPDATE process_steps SET step_order=? WHERE id=?", (i, s["id"]))
            flash("Etapa a fost ștearsă.", "info")
        return redirect(url_for("edit_process", process_id=process_id))
    steps = db.get_steps(process_id)
    users = db.get_all_users()
    return render_template("process_form.html", process=process, steps=steps, users=users)

@app.route("/processes/<int:process_id>/delete", methods=["POST"])
@login_required
@role_required("admin")
def delete_process(process_id):
    process = db.get_process(process_id)
    if process:
        db.log_action(session["user_id"], session["username"], "Ștergere proces", "process", process_id, process["name"])
        db.delete_process(process_id)
        flash("Procesul a fost șters.", "info")
    return redirect(url_for("processes"))

@app.route("/processes/<int:process_id>")
@login_required
def view_process(process_id):
    process = db.get_process(process_id)
    if not process:
        abort(404)
    steps         = db.get_steps(process_id)
    all_instances = db.get_instances()
    proc_instances= [i for i in all_instances if i["process_id"] == process_id]
    return render_template("process_detail.html", process=process, steps=steps,
                           instances=proc_instances, eng=eng)

# ─────────────────────────────────────────────
# Process Instances
# ─────────────────────────────────────────────

@app.route("/instances")
@login_required
def instances():
    status_filter = request.args.get("status", "")
    # Admin vede toate instanțele, ceilalți doar pe ale lor
    user_id = None if session.get("role") == "admin" else session["user_id"]
    all_inst = db.get_instances(status=status_filter if status_filter else None, user_id=user_id)
    return render_template("instances.html", instances=all_inst, eng=eng,
                           status_filter=status_filter)

@app.route("/instances/start/<int:process_id>", methods=["GET", "POST"])
@login_required
def start_instance(process_id):
    process = db.get_process(process_id)
    if not process or process["status"] != "active":
        flash("Procesul nu este disponibil pentru pornire.", "danger")
        return redirect(url_for("processes"))

    title_placeholder = _get_title_placeholder(process)
    steps = db.get_steps(process_id)

    first_step = steps[0] if steps else None

    if request.method == "POST":
        title       = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        priority    = request.form.get("priority", "normal")
        if not title:
            flash("Titlul instanței este obligatoriu.", "danger")
            return render_template("start_instance.html", process=process,
                                   title_placeholder=title_placeholder,
                                   first_step=first_step)

        file = request.files.get("trigger_document")
        if first_step and first_step["requires_document"] and (not file or not file.filename):
            flash("Această etapă necesită atașarea unui document pentru a putea porni procesul.", "danger")
            return render_template("start_instance.html", process=process,
                                   title_placeholder=title_placeholder,
                                   first_step=first_step)

        inst_id, error = eng.start_process_instance(
            process_id, title, description, session["user_id"], priority
        )
        if error:
            flash(error, "danger")
            return render_template("start_instance.html", process=process,
                                   title_placeholder=title_placeholder,
                                   first_step=first_step)

        if file and file.filename:
            file_data       = file.read()
            doc_description = request.form.get("doc_description",
                                               f"Document inițial — {title}").strip()
            tasks   = db.get_tasks_for_instance(inst_id)
            task_id = tasks[0]["id"] if tasks else None
            db.save_document(inst_id, task_id, file.filename, file_data,
                             file.content_type, len(file_data),
                             session["user_id"], doc_description)
            flash(f"Document '{file.filename}' atașat instanței.", "info")

        db.log_action(session["user_id"], session["username"],
                     "Pornire instanță proces", "instance", inst_id,
                     f"Proces: {process['name']} | Titlu: {title}")
        flash(f"Procesul '{title}' a fost pornit cu succes! ✅", "success")
        return redirect(url_for("view_instance", instance_id=inst_id))

    return render_template("start_instance.html", process=process,
                           title_placeholder=title_placeholder,
                           first_step=first_step)

@app.route("/instances/<int:instance_id>")
@login_required
def view_instance(instance_id):
    progress = eng.get_instance_progress(instance_id)
    if not progress:
        abort(404)
    instance = db.get_instance(instance_id)
    if instance and session.get("role") != "admin" and instance["started_by"] != session["user_id"]:
        flash("Nu ai acces la această instanță.", "danger")
        return redirect(url_for("instances"))
    tasks     = db.get_tasks_for_instance(instance_id)
    documents = db.get_documents(instance_id)
    return render_template("instance_detail.html", progress=progress,
                           tasks=tasks, documents=documents, eng=eng)

@app.route("/instances/<int:instance_id>/cancel", methods=["POST"])
@login_required
def cancel_instance(instance_id):
    instance = db.get_instance(instance_id)
    if instance and (instance["started_by"] == session["user_id"] or session["role"] == "admin"):
        db.update_instance_status(instance_id, "cancelled")
        db.log_action(session["user_id"], session["username"],
                     "Anulare instanță", "instance", instance_id)
        flash("Instanța a fost anulată.", "warning")
    return redirect(url_for("view_instance", instance_id=instance_id))

@app.route("/instances/<int:instance_id>/upload", methods=["POST"])
@login_required
def upload_document(instance_id):
    if "file" not in request.files:
        flash("Nu a fost selectat niciun fișier.", "danger")
        return redirect(url_for("view_instance", instance_id=instance_id))
    file = request.files["file"]
    if file.filename == "":
        flash("Niciun fișier selectat.", "danger")
        return redirect(url_for("view_instance", instance_id=instance_id))
    task_id     = request.form.get("task_id") or None
    description = request.form.get("doc_description", "")
    file_data   = file.read()
    db.save_document(instance_id, task_id, file.filename, file_data,
                    file.content_type, len(file_data), session["user_id"], description)
    flash(f"Documentul '{file.filename}' a fost încărcat.", "success")
    return redirect(url_for("view_instance", instance_id=instance_id))

@app.route("/documents/<int:doc_id>/download")
@login_required
def download_document(doc_id):
    doc = db.get_document(doc_id)
    if not doc:
        abort(404)
    return send_file(
        io.BytesIO(doc["file_data"]),
        download_name=doc["filename"],
        as_attachment=True,
        mimetype=doc["file_type"] or "application/octet-stream"
    )

# ─────────────────────────────────────────────
# Tasks
# ─────────────────────────────────────────────

@app.route("/tasks")
@login_required
def my_tasks():
    status_filter = request.args.get("status", "")
    tasks   = db.get_my_tasks(session["user_id"], status=status_filter if status_filter else None)
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    return render_template("my_tasks.html", tasks=tasks, eng=eng,
                           now_str=now_str, status_filter=status_filter)

@app.route("/tasks/<int:task_id>", methods=["GET", "POST"])
@login_required
def task_detail(task_id):
    task = db.get_task(task_id)
    if not task:
        abort(404)
    if task["assigned_to"] != session["user_id"] and session["role"] != "admin":
        flash("Nu ai acces la această sarcină.", "danger")
        return redirect(url_for("my_tasks"))
    if request.method == "POST":
        action = request.form.get("action")
        if action == "start":
            db.start_task(task_id)
            flash("Sarcina a fost marcată ca 'În progres'.", "info")
        elif action == "add_comment":
            comment_content = request.form.get("content", "").strip()
            if comment_content:
                db.add_comment(task_id, session["user_id"], comment_content)
                flash("Comentariul a fost adăugat.", "success")
        elif action == "upload_task_doc":
            file = request.files.get("task_file")
            if file and file.filename:
                file_data = file.read()
                doc_desc  = request.form.get("task_doc_description",
                                             f"Document etapă: {task['step_name']}").strip()
                db.save_document(task["instance_id"], task_id, file.filename, file_data,
                                 file.content_type, len(file_data),
                                 session["user_id"], doc_desc)
                flash(f"Documentul '{file.filename}' a fost atașat sarcinii.", "success")
            else:
                flash("Niciun fișier selectat.", "danger")
        elif action in ("complete", "approve", "reject"):
            notes  = request.form.get("notes", "").strip()
            result = {"approve": "approved", "reject": "rejected"}.get(action, "")

            if task["requires_document"]:
                existing_docs = db.get_documents(task["instance_id"])
                task_docs = [d for d in existing_docs if d["task_id"] == task_id]
                if not task_docs:
                    flash("⚠️ Această etapă necesită un document atașat înainte de a putea fi finalizată. "
                          "Folosește secțiunea 'Atașează Document' de mai jos.", "warning")
                    comments  = db.get_comments(task_id)
                    documents = existing_docs
                    return render_template("task_detail.html", task=task, comments=comments,
                                           documents=documents, eng=eng)

            file = request.files.get("completion_file")
            if file and file.filename:
                file_data = file.read()
                doc_desc  = request.form.get("completion_doc_description",
                                             f"Document finalizare: {task['step_name']}").strip()
                db.save_document(task["instance_id"], task_id, file.filename, file_data,
                                 file.content_type, len(file_data),
                                 session["user_id"], doc_desc)

            success, message = eng.advance_instance(
                task["instance_id"], task_id,
                result=result, notes=notes,
                completed_by_id=session["user_id"]
            )
            status_verb = "respinsă" if action == "reject" else "finalizată"
            db.log_action(session["user_id"], session["username"],
                         f"Sarcină {status_verb}", "task", task_id,
                         f"Instanță: {task['instance_title']}")
            flash(message, "success" if success else "danger")
            return redirect(url_for("my_tasks"))
        return redirect(url_for("task_detail", task_id=task_id))
    comments  = db.get_comments(task_id)
    documents = db.get_documents(task["instance_id"])
    return render_template("task_detail.html", task=task, comments=comments,
                           documents=documents, eng=eng)

# ─────────────────────────────────────────────
# Reports
# ─────────────────────────────────────────────

@app.route("/reports")
@login_required
@role_required("admin", "manager")
def reports():
    stats       = db.get_stats()
    by_month    = db.get_instances_by_month()
    by_status   = db.get_tasks_by_status()
    performance = db.get_process_performance()

    month_labels = [r["month"]  for r in by_month]
    month_data   = [r["count"]  for r in by_month]
    status_labels= [r["status"] for r in by_status]
    status_data  = [r["count"]  for r in by_status]

    status_colors = {
        "pending":     "#ffc107",
        "in_progress": "#0dcaf0",
        "completed":   "#198754",
        "rejected":    "#dc3545",
    }
    status_bg = [status_colors.get(s, "#6c757d") for s in status_labels]

    return render_template("reports.html",
        stats=stats,
        month_labels=json.dumps(month_labels),
        month_data=json.dumps(month_data),
        status_labels=json.dumps(status_labels),
        status_data=json.dumps(status_data),
        status_bg=json.dumps(status_bg),
        performance=performance,
        eng=eng,
    )

# ─────────────────────────────────────────────
# Admin Panel
# ─────────────────────────────────────────────

@app.route("/admin")
@login_required
@role_required("admin")
def admin():
    users = db.get_all_users()
    logs  = db.get_audit_logs(50)
    stats = db.get_stats()
    return render_template("admin.html", users=users, logs=logs, stats=stats)

@app.route("/admin/users/<int:user_id>/edit", methods=["GET", "POST"])
@login_required
@role_required("admin")
def edit_user(user_id):
    user = db.get_user_by_id(user_id)
    if not user:
        abort(404)
    if request.method == "POST":
        full_name    = request.form.get("full_name", "").strip()
        email        = request.form.get("email", "").strip()
        department   = request.form.get("department", "").strip()
        role         = request.form.get("role", "employee")
        is_active    = 1 if request.form.get("is_active") else 0
        new_password = request.form.get("new_password", "").strip()
        db.update_user(user_id, full_name, email, department, role, is_active)
        if new_password:
            db.update_password(user_id, new_password)
        db.log_action(session["user_id"], session["username"],
                     "Editare utilizator", "user", user_id, f"User: {user['username']}")
        flash("Utilizatorul a fost actualizat.", "success")
        return redirect(url_for("admin"))
    return render_template("edit_user.html", user=user)


@app.route("/admin/users/new", methods=["GET", "POST"])
@login_required
@role_required("admin")
def create_user_admin():
    spaces = db.get_all_spaces_flat()
    if request.method == "POST":
        username   = request.form.get("username", "").strip()
        email      = request.form.get("email", "").strip()
        password   = request.form.get("password", "").strip()
        full_name  = request.form.get("full_name", "").strip()
        department = request.form.get("department", "").strip()
        role       = request.form.get("role", "employee")

        if not all([username, email, password, full_name]):
            flash("Completați toate câmpurile obligatorii.", "danger")
            return render_template("create_user.html", spaces=spaces)
        try:
            db.create_user(username, email, password, full_name, department, role)
            new_user = db.get_user_by_username(username)
            for space in spaces:
                perm = request.form.get(f"perm_{space['id']}", "")
                if perm:
                    db.set_permission(space['id'], None, new_user['id'],
                                      "", perm, session["user_id"])
            db.log_action(session["user_id"], session["username"],
                          "Creare utilizator din admin", "user", new_user['id'],
                          f"User nou: {username} | Rol: {role}")
            flash(f"Utilizatorul '{username}' a fost creat cu rolul '{role}'.", "success")
            return redirect(url_for("admin"))
        except sqlite3.IntegrityError:
            flash("Username-ul sau emailul există deja.", "danger")
    return render_template("create_user.html", spaces=spaces)

@app.route("/admin/reset", methods=["POST"])
@login_required
@role_required("admin")
def reset_app():
    confirm = request.form.get("confirm_reset", "").strip()
    if confirm != "RESET":
        flash("Confirmare incorectă. Scrie exact: RESET", "danger")
        return redirect(url_for("admin"))
    try:
        db.reset_app_data()
        db.log_action(session["user_id"], session["username"],
                      "RESET COMPLET AL APLICAȚIEI", "system", 0,
                      "Toate datele operaționale au fost șterse și resetate la starea inițială.")
        flash("✅ Aplicația a fost resetată cu succes la starea inițială. Datele demo au fost re-create.", "success")
    except Exception as e:
        flash(f"❌ Eroare la reset: {e}", "danger")
    return redirect(url_for("admin"))

@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    user = get_current_user()
    if request.method == "POST":
        full_name    = request.form.get("full_name", "").strip()
        department   = request.form.get("department", "").strip()
        old_password = request.form.get("old_password", "")
        new_password = request.form.get("new_password", "")
        db.update_user(user["id"], full_name, user["email"], department, user["role"], user["is_active"])
        session["full_name"] = full_name
        if old_password and new_password:
            if db.verify_password(old_password, user["password_hash"]):
                db.update_password(user["id"], new_password)
                flash("Parola a fost schimbată cu succes.", "success")
            else:
                flash("Parola veche este incorectă.", "danger")
                return redirect(url_for("profile"))
        flash("Profilul a fost actualizat.", "success")
        return redirect(url_for("profile"))
    return render_template("profile.html", user=user)

# ─────────────────────────────────────────────
# API Endpoints (JSON)
# ─────────────────────────────────────────────

@app.route("/api/stats")
@login_required
def api_stats():
    return jsonify(db.get_stats())

# ─────────────────────────────────────────────
# Context Processors & Filters
# ─────────────────────────────────────────────

@app.context_processor
def inject_globals():
    pending_count = 0
    if "user_id" in session:
        tasks = db.get_my_tasks(session["user_id"], status="pending")
        pending_count = len(tasks)
    return dict(pending_count=pending_count, now=datetime.now(timezone.utc))

@app.template_filter("datetime_fmt")
def datetime_fmt(value, fmt="%d.%m.%Y %H:%M"):
    if not value:
        return "—"
    try:
        if isinstance(value, str):
            value = datetime.fromisoformat(value.replace("Z", ""))
        return value.strftime(fmt)
    except (ValueError, TypeError):
        return str(value)

@app.template_filter("date_fmt")
def date_fmt(value):
    return datetime_fmt(value, "%d.%m.%Y")


# ─────────────────────────────────────────────
# ECM ROUTES
# ─────────────────────────────────────────────

def _require_ecm_perm(space_id, doc_id, level='read'):
    if session.get('role') == 'admin':
        return True
    ok = db.user_has_permission(session['user_id'], session['role'], space_id, doc_id, level)
    if not ok:
        flash("Nu ai permisiunile necesare pentru această acțiune.", "danger")
    return ok

@app.route("/ecm")
@login_required
def ecm_home():
    root_spaces   = db.get_root_spaces()
    recent_docs   = db.get_recent_documents(8)
    stats         = db.get_ecm_stats()
    content_types = db.get_all_content_types()
    return render_template("ecm/home.html",
        root_spaces=root_spaces, recent_docs=recent_docs,
        stats=stats, content_types=content_types, ecm=ecm)

@app.route("/ecm/spaces/new", methods=["GET", "POST"])
@login_required
@role_required("admin", "manager")
def ecm_new_space():
    parent_id = request.args.get("parent_id", type=int)
    all_spaces = db.get_all_spaces_flat()
    if request.method == "POST":
        name      = request.form.get("name","").strip()
        desc      = request.form.get("description","").strip()
        parent_id = request.form.get("parent_id") or None
        icon      = request.form.get("icon","bi-folder")
        color     = request.form.get("color","#0d6efd")
        if not name:
            flash("Numele spațiului este obligatoriu.", "danger")
        else:
            space_id = db.create_space(name, desc, int(parent_id) if parent_id else None,
                                       icon, color, session["user_id"])
            db.log_action(session["user_id"], session["username"],
                          "Creare spațiu ECM", "ecm_space", space_id, name)
            flash(f"Spațiul '{name}' a fost creat.", "success")
            return redirect(url_for("ecm_space", space_id=space_id))
    return render_template("ecm/space_form.html",
                           space=None, all_spaces=all_spaces, parent_id=parent_id)

@app.route("/ecm/spaces/<int:space_id>")
@login_required
def ecm_space(space_id):
    space = db.get_space(space_id)
    if not space:
        abort(404)
    if not _require_ecm_perm(space_id, None, 'read'):
        return redirect(url_for("ecm_home"))
    children      = db.get_child_spaces(space_id)
    documents     = db.get_space_documents(space_id)
    breadcrumb    = db.get_space_breadcrumb(space_id)
    content_types = db.get_all_content_types()
    perms         = db.get_permissions(space_id=space_id)
    all_users     = db.get_all_users()
    rules         = db.get_space_rules(space_id)
    all_processes = db.get_all_processes()
    return render_template("ecm/space.html",
        space=space, children=children, documents=documents,
        breadcrumb=breadcrumb, content_types=content_types,
        perms=perms, all_users=all_users, rules=rules,
        all_processes=all_processes, ecm=ecm,
        PERMISSIONS=db.PERMISSIONS)

@app.route("/ecm/spaces/<int:space_id>/edit", methods=["GET", "POST"])
@login_required
@role_required("admin", "manager")
def ecm_edit_space(space_id):
    space = db.get_space(space_id)
    if not space:
        abort(404)
    all_spaces = db.get_all_spaces_flat()
    if request.method == "POST":
        name  = request.form.get("name","").strip()
        desc  = request.form.get("description","").strip()
        icon  = request.form.get("icon","bi-folder")
        color = request.form.get("color","#0d6efd")
        db.update_space(space_id, name, desc, icon, color)
        flash("Spațiul a fost actualizat.", "success")
        return redirect(url_for("ecm_space", space_id=space_id))
    return render_template("ecm/space_form.html",
                           space=space, all_spaces=all_spaces, parent_id=space["parent_id"])

@app.route("/ecm/spaces/<int:space_id>/rules", methods=["POST"])
@login_required
@role_required("admin","manager")
def ecm_space_rules(space_id):
    action = request.form.get("action")
    if action == "add":
        db.add_space_rule(
            space_id,
            request.form.get("rule_name","").strip(),
            request.form.get("trigger_event","on_upload"),
            'any',
            '',
            request.form.get("action_type","start_process"),
            request.form.get("action_value","").strip(),
            session["user_id"]
        )
        flash("Regulă adăugată.", "success")
    elif action == "toggle":
        db.toggle_space_rule(int(request.form.get("rule_id")))
        flash("Starea regulii a fost schimbată.", "info")
    elif action == "delete":
        db.delete_space_rule(int(request.form.get("rule_id")))
        flash("Regulă ștearsă.", "info")
    return redirect(url_for("ecm_space", space_id=space_id))

@app.route("/ecm/upload/<int:space_id>", methods=["GET", "POST"])
@login_required
def ecm_upload(space_id):
    space = db.get_space(space_id)
    if not space:
        abort(404)
    if not _require_ecm_perm(space_id, None, 'write'):
        return redirect(url_for("ecm_space", space_id=space_id))
    content_types = db.get_all_content_types()
    if request.method == "POST":
        file = request.files.get("file")
        if not file or not file.filename:
            flash("Selectează un fișier.", "danger")
            return redirect(request.url)
        ct_id   = request.form.get("content_type_id") or None
        name    = request.form.get("name","").strip() or file.filename
        desc    = request.form.get("description","").strip()
        tags    = request.form.get("tags","").strip()
        comment = request.form.get("version_comment","Versiune inițială").strip()
        linked  = request.form.get("linked_instance_id") or None
        file_data = file.read()
        doc_id = db.create_ecm_document(
            space_id, ct_id, name, desc,
            file.filename, file_data, file.content_type, len(file_data),
            session["user_id"], tags, linked, comment
        )
        if ct_id:
            fields = db.get_content_type_fields(ct_id)
            meta   = {f_['field_name']: request.form.get(f"meta_{f_['field_name']}","")
                      for f_ in fields if request.form.get(f"meta_{f_['field_name']}")}
            if meta:
                db.save_document_metadata(doc_id, meta)
        _apply_space_rules(space_id, doc_id, 'on_upload')
        db.log_action(session["user_id"], session["username"],
                      "Upload document ECM", "ecm_document", doc_id, name)
        flash("Documentul a fost încărcat cu succes.", "success")
        return redirect(url_for("ecm_document", doc_id=doc_id))
    preselect_ct     = request.args.get("ct_id", type=int)
    preselect_fields = db.get_content_type_fields(preselect_ct) if preselect_ct else []
    active_instances = db.get_instances(status='running')
    return render_template("ecm/upload.html",
        space=space, content_types=content_types,
        preselect_ct=preselect_ct, preselect_fields=preselect_fields,
        instances=active_instances, ecm=ecm)

def _apply_space_rules(space_id, doc_id, event):
    for rule in db.get_space_rules(space_id):
        if not rule['is_active'] or rule['trigger_event'] != event:
            continue
        if rule['action_type'] == 'start_process':
            try:
                proc_id = int(rule['action_value'])
                doc     = db.get_ecm_document(doc_id)
                title   = f"[Auto] {doc['name']}" if doc else f"[Auto] Doc #{doc_id}"
                inst_id, err = eng.start_process_instance(
                    proc_id, title,
                    f"Declanșat automat de regula: {rule['rule_name']}",
                    session['user_id']
                )
                if inst_id:
                    db.link_ecm_document_to_instance(doc_id, inst_id)
                    db.log_action(session["user_id"], session["username"],
                                  f"Proces pornit automat (regulă folder): {rule['rule_name']}",
                                  "ecm_document", doc_id)
            except Exception as e:
                print(f"Eroare la aplicarea regulii de folder {rule['rule_name']}: {e}")

@app.route("/ecm/documents/<int:doc_id>")
@login_required
def ecm_document(doc_id):
    doc = db.get_ecm_document(doc_id)
    if not doc:
        abort(404)
    if not _require_ecm_perm(doc['space_id'], doc_id, 'read'):
        return redirect(url_for("ecm_home"))
    versions         = db.get_document_versions(doc_id)
    metadata         = db.get_document_metadata(doc_id)
    perms            = db.get_permissions(document_id=doc_id)
    space_perms      = db.get_permissions(space_id=doc['space_id'])
    breadcrumb       = db.get_space_breadcrumb(doc['space_id'])
    ct_fields        = db.get_content_type_fields(doc['content_type_id']) if doc['content_type_id'] else []
    all_users        = db.get_all_users()
    linked_instances = db.get_instances_for_ecm_document(doc_id)
    active_processes = db.get_all_processes(status="active")
    return render_template("ecm/document.html",
        doc=doc, versions=versions, metadata=metadata,
        perms=perms, space_perms=space_perms,
        breadcrumb=breadcrumb, ct_fields=ct_fields,
        all_users=all_users, ecm=ecm,
        PERMISSIONS=db.PERMISSIONS,
        linked_instances=linked_instances,
        active_processes=active_processes,
        eng=eng,   # <── asta lipsea
    )

@app.route("/ecm/documents/<int:doc_id>/start-workflow", methods=["POST"])
@login_required
def ecm_start_workflow(doc_id):
    doc = db.get_ecm_document(doc_id)
    if not doc:
        abort(404)
    if not _require_ecm_perm(doc['space_id'], doc_id, 'read'):
        return redirect(url_for("ecm_home"))

    process_id  = request.form.get("process_id", type=int)
    title       = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    priority    = request.form.get("priority", "normal")

    if not process_id or not title:
        flash("Selectează un proces și completează titlul.", "danger")
        return redirect(url_for("ecm_document", doc_id=doc_id))

    process = db.get_process(process_id)
    if not process or process["status"] != "active":
        flash("Procesul selectat nu este disponibil.", "danger")
        return redirect(url_for("ecm_document", doc_id=doc_id))

    inst_id, error = eng.start_process_instance(
        process_id, title, description, session["user_id"], priority
    )
    if error:
        flash(error, "danger")
        return redirect(url_for("ecm_document", doc_id=doc_id))

    db.link_ecm_document_to_instance(doc_id, inst_id)

    tasks   = db.get_tasks_for_instance(inst_id)
    task_id = tasks[0]["id"] if tasks else None
    ver     = db.get_version(doc_id, doc["current_version"])
    if ver:
        db.save_document(
            inst_id, task_id,
            ver["filename"], ver["file_data"],
            ver["file_type"], ver["file_size"],
            session["user_id"],
            f"Document ECM: {doc['name']} (v{doc['current_version']})"
        )

    db.log_action(session["user_id"], session["username"],
                  "Pornire workflow din document ECM", "ecm_document", doc_id,
                  f"Proces: {process['name']} | Instanță: {inst_id} | Document: {doc['name']}")

    flash(f"Workflow-ul «{title}» a fost pornit! Documentul a fost atașat automat. ✅", "success")
    return redirect(url_for("view_instance", instance_id=inst_id))

@app.route("/ecm/documents/<int:doc_id>/edit", methods=["POST"])
@login_required
def ecm_edit_document(doc_id):
    doc = db.get_ecm_document(doc_id)
    if not doc or not _require_ecm_perm(doc['space_id'], doc_id, 'write'):
        abort(403)
    db.update_ecm_document_meta(
        doc_id,
        request.form.get("name","").strip(),
        request.form.get("description","").strip(),
        request.form.get("tags","").strip(),
        request.form.get("content_type_id") or None
    )
    ct_id = request.form.get("content_type_id")
    if ct_id:
        fields = db.get_content_type_fields(int(ct_id))
        meta   = {f['field_name']: request.form.get(f"meta_{f['field_name']}","") for f in fields}
        db.save_document_metadata(doc_id, meta)
    flash("Documentul a fost actualizat.", "success")
    return redirect(url_for("ecm_document", doc_id=doc_id))

@app.route("/ecm/documents/<int:doc_id>/new-version", methods=["POST"])
@login_required
def ecm_new_version(doc_id):
    doc = db.get_ecm_document(doc_id)
    if not doc:
        abort(404)
    if not _require_ecm_perm(doc['space_id'], doc_id, 'write'):
        return redirect(url_for("ecm_document", doc_id=doc_id))
    if doc['is_checked_out'] and doc['checked_out_by'] != session['user_id'] and session['role'] != 'admin':
        flash("Documentul este blocat de altcineva (check-out activ).", "danger")
        return redirect(url_for("ecm_document", doc_id=doc_id))
    file = request.files.get("file")
    if not file or not file.filename:
        flash("Selectează un fișier.", "danger")
        return redirect(url_for("ecm_document", doc_id=doc_id))
    comment  = request.form.get("comment","").strip() or "Versiune nouă"
    is_major = 1 if request.form.get("is_major") else 0
    file_data = file.read()
    if doc['is_checked_out'] and doc['checked_out_by'] == session['user_id']:
        new_ver = db.checkin_document(doc_id, file.filename, file_data,
                                       file.content_type, len(file_data),
                                       comment, is_major, session['user_id'])
        flash(f"Check-in finalizat. Versiunea {new_ver} salvată.", "success")
    else:
        new_ver = db.add_version(doc_id, file.filename, file_data,
                                  file.content_type, len(file_data),
                                  comment, is_major, session['user_id'])
        flash(f"Versiunea {new_ver} a fost adăugată.", "success")
    return redirect(url_for("ecm_document", doc_id=doc_id))

@app.route("/ecm/documents/<int:doc_id>/checkout", methods=["POST"])
@login_required
def ecm_checkout(doc_id):
    doc = db.get_ecm_document(doc_id)
    if not doc:
        abort(404)
    if doc['is_checked_out']:
        flash("Documentul este deja blocat pentru editare.", "warning")
    else:
        db.checkout_document(doc_id, session['user_id'])
        flash("Document blocat (check-out). Editează și fă check-in când termini.", "success")
    return redirect(url_for("ecm_document", doc_id=doc_id))

@app.route("/ecm/documents/<int:doc_id>/discard-checkout", methods=["POST"])
@login_required
def ecm_discard_checkout(doc_id):
    doc = db.get_ecm_document(doc_id)
    if not doc:
        abort(404)
    if doc['checked_out_by'] == session['user_id'] or session['role'] == 'admin':
        db.discard_checkout(doc_id)
        flash("Check-out anulat.", "info")
    return redirect(url_for("ecm_document", doc_id=doc_id))

@app.route("/ecm/documents/<int:doc_id>/download")
@app.route("/ecm/documents/<int:doc_id>/download/<int:version>")
@login_required
def ecm_download(doc_id, version=None):
    doc = db.get_ecm_document(doc_id)
    if not doc:
        abort(404)
    if not _require_ecm_perm(doc['space_id'], doc_id, 'read'):
        abort(403)
    ver = version or doc['current_version']
    row = db.get_version(doc_id, ver)
    if not row:
        abort(404)
    return send_file(
        io.BytesIO(row['file_data']),
        download_name=row['filename'],
        as_attachment=True,
        mimetype=row['file_type'] or 'application/octet-stream'
    )

@app.route("/ecm/documents/<int:doc_id>/preview")
@login_required
def ecm_preview(doc_id):
    doc = db.get_ecm_document(doc_id)
    if not doc:
        abort(404)
    row = db.get_version(doc_id, doc['current_version'])
    if not row:
        abort(404)
    return send_file(
        io.BytesIO(row['file_data']),
        download_name=row['filename'],
        as_attachment=False,
        mimetype=row['file_type'] or 'application/octet-stream'
    )

@app.route("/ecm/documents/<int:doc_id>/delete", methods=["POST"])
@login_required
def ecm_delete_document(doc_id):
    doc = db.get_ecm_document(doc_id)
    if not doc:
        abort(404)
    if not _require_ecm_perm(doc['space_id'], doc_id, 'delete'):
        return redirect(url_for("ecm_document", doc_id=doc_id))
    space_id = doc['space_id']
    db.soft_delete_document(doc_id, session['user_id'])
    flash("Documentul a fost mutat în Coșul de Gunoi.", "info")
    return redirect(url_for("ecm_space", space_id=space_id))

@app.route("/ecm/documents/<int:doc_id>/permissions", methods=["POST"])
@login_required
@role_required("admin","manager")
def ecm_set_permission(doc_id):
    doc = db.get_ecm_document(doc_id)
    if not doc:
        abort(404)
    action = request.form.get("action")
    if action == "add":
        user_id = request.form.get("user_id") or None
        role    = request.form.get("role","")
        perm    = request.form.get("permission","read")
        db.set_permission(None, doc_id, int(user_id) if user_id else None,
                          role, perm, session['user_id'])
        flash("Permisiunea a fost salvată.", "success")
    elif action == "remove":
        db.remove_permission(int(request.form.get("perm_id")))
        flash("Permisiunea a fost eliminată.", "info")
    return redirect(url_for("ecm_document", doc_id=doc_id))

@app.route("/ecm/spaces/<int:space_id>/permissions", methods=["POST"])
@login_required
@role_required("admin","manager")
def ecm_set_space_permission(space_id):
    action = request.form.get("action")
    if action == "add":
        user_id = request.form.get("user_id") or None
        role    = request.form.get("role","")
        perm    = request.form.get("permission","read")
        db.set_permission(space_id, None, int(user_id) if user_id else None,
                          role, perm, session['user_id'])
        flash("Permisiunea a fost salvată pe spațiu.", "success")
    elif action == "remove":
        db.remove_permission(int(request.form.get("perm_id")))
        flash("Permisiunea eliminată.", "info")
    return redirect(url_for("ecm_space", space_id=space_id))

@app.route("/ecm/search")
@login_required
def ecm_search():
    query    = request.args.get("q","").strip()
    space_id = request.args.get("space_id", type=int)
    ct_id    = request.args.get("ct_id", type=int)
    results  = db.search_documents(query, space_id, ct_id) if query else []
    content_types = db.get_all_content_types()
    all_spaces    = db.get_all_spaces_flat()
    return render_template("ecm/search.html",
        query=query, results=results,
        content_types=content_types, all_spaces=all_spaces,
        space_id=space_id, ct_id=ct_id, ecm=ecm)

@app.route("/ecm/content-types")
@login_required
@role_required("admin","manager")
def ecm_content_types():
    cts = db.get_all_content_types()
    return render_template("ecm/content_types.html", cts=cts, ecm=ecm)

@app.route("/ecm/content-types/new", methods=["GET","POST"])
@login_required
@role_required("admin")
def ecm_new_content_type():
    if request.method == "POST":
        name  = request.form.get("name","").strip()
        desc  = request.form.get("description","").strip()
        icon  = request.form.get("icon","bi-file-earmark")
        color = request.form.get("color","#6c757d")
        if not name:
            flash("Numele este obligatoriu.", "danger")
        else:
            ct_id = db.create_content_type(name, desc, icon, color)
            flash("Tip de conținut creat.", "success")
            return redirect(url_for("ecm_edit_content_type", ct_id=ct_id))
    return render_template("ecm/ct_form.html", ct=None)

@app.route("/ecm/content-types/<int:ct_id>/edit", methods=["GET","POST"])
@login_required
@role_required("admin")
def ecm_edit_content_type(ct_id):
    ct = db.get_content_type(ct_id)
    if not ct:
        abort(404)
    fields = db.get_content_type_fields(ct_id)
    if request.method == "POST":
        action = request.form.get("action")
        if action == "add_field":
            all_fields = db.get_content_type_fields(ct_id)
            db.add_content_type_field(
                ct_id,
                request.form.get("field_name","").strip().replace(" ","_").lower(),
                request.form.get("field_label","").strip(),
                request.form.get("field_type","text"),
                request.form.get("field_options","").strip(),
                1 if request.form.get("is_required") else 0,
                len(all_fields) + 1
            )
            flash("Câmp adăugat.", "success")
        elif action == "delete_field":
            db.delete_content_type_field(int(request.form.get("field_id")))
            flash("Câmp șters.", "info")
        return redirect(url_for("ecm_edit_content_type", ct_id=ct_id))
    return render_template("ecm/ct_form.html", ct=ct, fields=fields)

@app.route("/ecm/trash")
@login_required
def ecm_trash():
    is_admin = session['role'] == 'admin'
    items    = db.get_trash(session['user_id'], is_admin)
    return render_template("ecm/trash.html", items=items, is_admin=is_admin)

@app.route("/ecm/trash/<int:trash_id>/restore", methods=["POST"])
@login_required
def ecm_restore(trash_id):
    db.restore_document(trash_id)
    flash("Documentul a fost restaurat.", "success")
    return redirect(url_for("ecm_trash"))

@app.route("/ecm/trash/<int:trash_id>/delete", methods=["POST"])
@login_required
def ecm_permanent_delete(trash_id):
    db.permanent_delete(trash_id)
    flash("Documentul a fost șters definitiv.", "danger")
    return redirect(url_for("ecm_trash"))

@app.route("/ecm/api/ct-fields/<int:ct_id>")
@login_required
def ecm_api_ct_fields(ct_id):
    fields = db.get_content_type_fields(ct_id)
    return jsonify([dict(f) for f in fields])


# ─────────────────────────────────────────────
# INVOICE ROUTES
# ─────────────────────────────────────────────

@app.route("/invoices")
@login_required
def invoices():
    status_filter = request.args.get("status", "all")
    cat_filter    = request.args.get("category", "")
    mine_only     = request.args.get("mine", "0") == "1"
    user_id = session["user_id"] if mine_only else None
    invs = db.get_all_invoices(
        status       = None if status_filter == "all" else status_filter,
        submitted_by = user_id,
        category     = cat_filter if cat_filter else None
    )
    stats    = db.get_invoice_stats()
    awaiting = db.get_invoices_awaiting_me(session["user_id"], session["role"])
    return render_template("invoices/list.html",
        invoices=invs, stats=stats, awaiting=awaiting,
        status_filter=status_filter, cat_filter=cat_filter,
        mine_only=mine_only, inv_eng=inv_eng)

@app.route("/invoices/new", methods=["GET", "POST"])
@login_required
def new_invoice():
    if request.method == "POST":
        try:
            amount     = float(request.form.get("amount", 0))
            vat_rate   = float(request.form.get("vat_rate", 19))
            vat_amount = round(amount * vat_rate / 100, 2)
            total      = round(amount + vat_amount, 2)
            data = {
                'invoice_number': request.form.get("invoice_number","").strip(),
                'vendor_name':    request.form.get("vendor_name","").strip(),
                'vendor_cui':     request.form.get("vendor_cui","").strip(),
                'vendor_iban':    request.form.get("vendor_iban","").strip(),
                'invoice_date':   request.form.get("invoice_date",""),
                'due_date':       request.form.get("due_date",""),
                'amount':         amount, 'vat_rate': vat_rate,
                'vat_amount':     vat_amount, 'total_amount': total,
                'currency':       request.form.get("currency","RON"),
                'category':       request.form.get("category",""),
                'cost_center':    request.form.get("cost_center","").strip(),
                'description':    request.form.get("description","").strip(),
                'internal_notes': request.form.get("internal_notes","").strip(),
            }
            if not data['invoice_number'] or not data['vendor_name'] or not data['invoice_date']:
                flash("Completați câmpurile obligatorii: Număr factură, Furnizor, Dată.", "danger")
                return render_template("invoices/form.html", invoice=None, inv_eng=inv_eng)
            file = request.files.get("file")
            if file and file.filename:
                file_data = file.read()
                data.update({'filename': file.filename, 'file_data': file_data,
                             'file_type': file.content_type, 'file_size': len(file_data)})
            inv_id = db.create_invoice(data, session["user_id"])
            db.add_invoice_history(inv_id, session["user_id"], session["username"],
                                   "Factură creată", f"Nr: {data['invoice_number']} | Furnizor: {data['vendor_name']}")
            db.log_action(session["user_id"], session["username"],
                         "Creare factură", "invoice", inv_id, data['invoice_number'])
            flash("Factura a fost salvată ca ciornă.", "success")
            return redirect(url_for("invoice_detail", invoice_id=inv_id))
        except Exception as e:
            flash(f"Eroare la salvare: {e}", "danger")
    return render_template("invoices/form.html", invoice=None, inv_eng=inv_eng)

@app.route("/invoices/<int:invoice_id>")
@login_required
def invoice_detail(invoice_id):
    invoice = db.get_invoice(invoice_id)
    if not invoice:
        abort(404)
    chain          = db.get_approval_chain(invoice_id)
    history        = db.get_invoice_history(invoice_id)
    user_approval  = eng.get_user_action(invoice, session["user_id"], session["role"])
    threshold_info = eng.threshold_label(invoice["total_amount"])
    return render_template("invoices/detail.html",
        invoice=invoice, chain=chain, history=history,
        user_approval=user_approval, threshold_info=threshold_info, inv_eng=inv_eng)

@app.route("/invoices/<int:invoice_id>/edit", methods=["GET", "POST"])
@login_required
def edit_invoice(invoice_id):
    invoice = db.get_invoice(invoice_id)
    if not invoice:
        abort(404)
    if invoice["status"] not in ("draft", "returned"):
        flash("Poți edita doar facturi în stare Ciornă sau Returnate.", "warning")
        return redirect(url_for("invoice_detail", invoice_id=invoice_id))
    if invoice["submitted_by"] != session["user_id"] and session["role"] != "admin":
        flash("Nu ai permisiunea să editezi această factură.", "danger")
        return redirect(url_for("invoice_detail", invoice_id=invoice_id))
    if request.method == "POST":
        try:
            amount     = float(request.form.get("amount", 0))
            vat_rate   = float(request.form.get("vat_rate", 19))
            vat_amount = round(amount * vat_rate / 100, 2)
            total      = round(amount + vat_amount, 2)
            data = {
                'invoice_number': request.form.get("invoice_number","").strip(),
                'vendor_name':    request.form.get("vendor_name","").strip(),
                'vendor_cui':     request.form.get("vendor_cui","").strip(),
                'vendor_iban':    request.form.get("vendor_iban","").strip(),
                'invoice_date':   request.form.get("invoice_date",""),
                'due_date':       request.form.get("due_date",""),
                'amount':         amount, 'vat_rate': vat_rate,
                'vat_amount':     vat_amount, 'total_amount': total,
                'currency':       request.form.get("currency","RON"),
                'category':       request.form.get("category",""),
                'cost_center':    request.form.get("cost_center","").strip(),
                'description':    request.form.get("description","").strip(),
                'internal_notes': request.form.get("internal_notes","").strip(),
            }
            db.update_invoice_meta(invoice_id, data)
            file = request.files.get("file")
            if file and file.filename:
                file_data = file.read()
                db.update_invoice_file(invoice_id, file.filename,
                                       file_data, file.content_type, len(file_data))
            db.add_invoice_history(invoice_id, session["user_id"], session["username"],
                                   "Metadate actualizate", "")
            flash("Factura a fost actualizată.", "success")
            return redirect(url_for("invoice_detail", invoice_id=invoice_id))
        except Exception as e:
            flash(f"Eroare: {e}", "danger")
    return render_template("invoices/form.html", invoice=invoice, inv_eng=inv_eng)

@app.route("/invoices/<int:invoice_id>/submit", methods=["POST"])
@login_required
def submit_invoice(invoice_id):
    invoice = db.get_invoice(invoice_id)
    if not invoice:
        abort(404)
    if invoice["submitted_by"] != session["user_id"] and session["role"] != "admin":
        flash("Nu ai permisiunea să trimiți această factură.", "danger")
        return redirect(url_for("invoice_detail", invoice_id=invoice_id))
    ok, msg = eng.submit_invoice(invoice_id, session["user_id"], session["username"])
    flash(msg, "success" if ok else "danger")
    return redirect(url_for("invoice_detail", invoice_id=invoice_id))

@app.route("/invoices/<int:invoice_id>/action", methods=["POST"])
@login_required
def invoice_action(invoice_id):
    invoice = db.get_invoice(invoice_id)
    if not invoice:
        abort(404)
    action      = request.form.get("action")
    notes       = request.form.get("notes", "").strip()
    approval_id = int(request.form.get("approval_id", 0))
    user_approval = eng.get_user_action(invoice, session["user_id"], session["role"])
    if not user_approval or user_approval["id"] != approval_id:
        flash("Nu ești autorizat să acționezi pe acest nivel de aprobare.", "danger")
        return redirect(url_for("invoice_detail", invoice_id=invoice_id))
    if action == "approve":
        ok, msg = eng.approve_invoice_level(
            invoice_id, approval_id, session["user_id"], session["username"], notes)
    elif action == "reject":
        if not notes:
            flash("Motivul respingerii este obligatoriu.", "danger")
            return redirect(url_for("invoice_detail", invoice_id=invoice_id))
        ok, msg = eng.reject_invoice(
            invoice_id, approval_id, session["user_id"], session["username"], notes)
    elif action == "return":
        ok, msg = eng.return_invoice_for_correction(
            invoice_id, approval_id, session["user_id"], session["username"], notes)
    else:
        flash("Acțiune necunoscută.", "danger")
        return redirect(url_for("invoice_detail", invoice_id=invoice_id))
    flash(msg, "success" if ok else "danger")
    return redirect(url_for("invoice_detail", invoice_id=invoice_id))

@app.route("/invoices/<int:invoice_id>/download")
@login_required
def download_invoice_file(invoice_id):
    invoice = db.get_invoice(invoice_id)
    if not invoice or not invoice["file_data"]:
        abort(404)
    return send_file(
        io.BytesIO(invoice["file_data"]),
        download_name=invoice["filename"],
        as_attachment=True,
        mimetype=invoice["file_type"] or "application/octet-stream"
    )

@app.route("/invoices/<int:invoice_id>/delete", methods=["POST"])
@login_required
def delete_invoice(invoice_id):
    invoice = db.get_invoice(invoice_id)
    if not invoice:
        abort(404)
    if invoice["status"] not in ("draft", "rejected") and session["role"] != "admin":
        flash("Nu poți șterge o factură aflată în aprobare.", "danger")
        return redirect(url_for("invoice_detail", invoice_id=invoice_id))
    if invoice["submitted_by"] != session["user_id"] and session["role"] != "admin":
        flash("Nu ai permisiunea de ștergere.", "danger")
        return redirect(url_for("invoice_detail", invoice_id=invoice_id))
    db.delete_invoice(invoice_id)
    db.log_action(session["user_id"], session["username"], "Ștergere factură", "invoice", invoice_id)
    flash("Factura a fost ștearsă.", "info")
    return redirect(url_for("invoices"))


# ─────────────────────────────────────────────
# MODULE INITIALIZATION
# ─────────────────────────────────────────────

db.init_db()
db.init_invoice_tables()
db.init_ecm_tables()
db.seed_demo_data()
db.seed_ecm_data()

# ─────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────

if __name__ == "__main__":
    print("\n" + "="*60)
    print("  🏢 BPM - Business Process Management System")
    print("="*60)
    print("  Accesează: http://localhost:5000")
    print()
    print("  Conturi demo:")
    print("  👤 admin      / admin123   (Administrator)")
    print("  👤 manager1   / manager123 (Manager)")
    print("  👤 employee1  / angajat123 (Angajat)")
    print("="*60 + "\n")
    app.run(debug=True, host="0.0.0.0", port=5000)