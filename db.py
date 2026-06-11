"""
BPM Application - Database Layer (unified)
Conține: BPM core DB + Invoice tables + ECM tables
SQLite + Python sqlite3
"""
import sqlite3
import hashlib
import os
import json
from contextlib import contextmanager

DB_PATH = "bpm.db"

# Permissions levels (used in ECM module)
PERMISSIONS = {
    'read': 'Citire',
    'write': 'Scriere',
    'delete': 'Ștergere',
    'manage': 'Administrare'
}

@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.close()


# Password Utilities

def hash_password(password: str, salt: str = None) -> str:
    if not salt:
        salt = os.urandom(16).hex()
    h = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200_000).hex()
    return f"{salt}:{h}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, _ = stored.split(":", 1)
        return hash_password(password, salt) == stored
    except ValueError:
        return False


# Schema Initialization

def init_db():
    with get_db() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            full_name TEXT NOT NULL,
            department TEXT DEFAULT '',
            role TEXT DEFAULT 'employee',
            is_active INTEGER DEFAULT 1,
            created_at TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS processes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT DEFAULT '',
            category TEXT DEFAULT 'General',
            status TEXT DEFAULT 'draft',
            created_by INTEGER REFERENCES users(id),
            created_at TEXT DEFAULT (datetime('now')),
            updated_at TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS process_steps (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            process_id INTEGER REFERENCES processes(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            description TEXT DEFAULT '',
            step_order INTEGER NOT NULL,
            assigned_role TEXT DEFAULT 'employee',
            assigned_user_id INTEGER REFERENCES users(id),
            due_days INTEGER DEFAULT 3,
            is_approval INTEGER DEFAULT 0,
            requires_document INTEGER DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS process_instances (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            process_id INTEGER REFERENCES processes(id),
            title TEXT NOT NULL,
            description TEXT DEFAULT '',
            started_by INTEGER REFERENCES users(id),
            started_at TEXT DEFAULT (datetime('now')),
            completed_at TEXT,
            current_step_order INTEGER DEFAULT 1,
            status TEXT DEFAULT 'running',
            priority TEXT DEFAULT 'normal'
        );

        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            instance_id INTEGER REFERENCES process_instances(id),
            step_id INTEGER REFERENCES process_steps(id),
            assigned_to INTEGER REFERENCES users(id),
            created_at TEXT DEFAULT (datetime('now')),
            due_date TEXT,
            completed_at TEXT,
            status TEXT DEFAULT 'pending',
            result TEXT DEFAULT '',
            notes TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS comments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER REFERENCES tasks(id),
            user_id INTEGER REFERENCES users(id),
            content TEXT NOT NULL,
            created_at TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            instance_id INTEGER REFERENCES process_instances(id),
            task_id INTEGER REFERENCES tasks(id),
            filename TEXT NOT NULL,
            file_data BLOB,
            file_type TEXT DEFAULT '',
            file_size INTEGER DEFAULT 0,
            uploaded_by INTEGER REFERENCES users(id),
            uploaded_at TEXT DEFAULT (datetime('now')),
            description TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER REFERENCES users(id),
            username TEXT,
            action TEXT NOT NULL,
            entity_type TEXT DEFAULT '',
            entity_id INTEGER DEFAULT 0,
            details TEXT DEFAULT '',
            timestamp TEXT DEFAULT (datetime('now'))
        );
        """)


# Users

def create_user(username, email, password, full_name, department="", role="employee"):
    with get_db() as conn:
        conn.execute(
            "INSERT INTO users (username,email,password_hash,full_name,department,role) VALUES (?,?,?,?,?,?)",
            (username, email, hash_password(password), full_name, department, role)
        )


def get_user_by_username(username):
    with get_db() as conn:
        return conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()


def get_user_by_id(user_id):
    with get_db() as conn:
        return conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()


def get_all_users():
    with get_db() as conn:
        return conn.execute("SELECT * FROM users ORDER BY created_at DESC").fetchall()


def update_user(user_id, full_name, email, department, role, is_active):
    with get_db() as conn:
        conn.execute(
            "UPDATE users SET full_name=?,email=?,department=?,role=?,is_active=? WHERE id=?",
            (full_name, email, department, role, is_active, user_id)
        )


def update_password(user_id, new_password):
    with get_db() as conn:
        conn.execute("UPDATE users SET password_hash=? WHERE id=?",
                     (hash_password(new_password), user_id))


def get_users_by_role(role):
    with get_db() as conn:
        return conn.execute("SELECT * FROM users WHERE role=? AND is_active=1", (role,)).fetchall()


# Processes

def create_process(name, description, category, created_by):
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO processes (name,description,category,created_by) VALUES (?,?,?,?)",
            (name, description, category, created_by)
        )
        return cur.lastrowid


def get_process(process_id):
    with get_db() as conn:
        return conn.execute("SELECT * FROM processes WHERE id=?", (process_id,)).fetchone()


def get_all_processes(status=None):
    with get_db() as conn:
        if status:
            return conn.execute(
                "SELECT p.*,u.full_name as creator_name FROM processes p LEFT JOIN users u ON p.created_by=u.id WHERE p.status=? ORDER BY p.created_at DESC",
                (status,)
            ).fetchall()
        return conn.execute(
            "SELECT p.*,u.full_name as creator_name FROM processes p LEFT JOIN users u ON p.created_by=u.id ORDER BY p.created_at DESC"
        ).fetchall()


def update_process(process_id, name, description, category, status):
    with get_db() as conn:
        conn.execute(
            "UPDATE processes SET name=?,description=?,category=?,status=?,updated_at=datetime('now') WHERE id=?",
            (name, description, category, status, process_id)
        )


def delete_process(process_id):
    with get_db() as conn:
        conn.execute("DELETE FROM process_steps WHERE process_id=?", (process_id,))
        conn.execute("DELETE FROM processes WHERE id=?", (process_id,))


# Process Steps

def get_steps(process_id):
    with get_db() as conn:
        return conn.execute(
            "SELECT ps.*,u.full_name as assigned_user_name FROM process_steps ps LEFT JOIN users u ON ps.assigned_user_id=u.id WHERE ps.process_id=? ORDER BY ps.step_order",
            (process_id,)
        ).fetchall()


def add_step(process_id, name, description, step_order, assigned_role, assigned_user_id, due_days, is_approval,
             requires_document):
    with get_db() as conn:
        conn.execute(
            "INSERT INTO process_steps (process_id,name,description,step_order,assigned_role,assigned_user_id,due_days,is_approval,requires_document) VALUES (?,?,?,?,?,?,?,?,?)",
            (process_id, name, description, step_order, assigned_role,
             assigned_user_id if assigned_user_id else None, due_days, is_approval, requires_document)
        )


def delete_step(step_id):
    with get_db() as conn:
        conn.execute("DELETE FROM process_steps WHERE id=?", (step_id,))


def delete_all_steps(process_id):
    with get_db() as conn:
        conn.execute("DELETE FROM process_steps WHERE process_id=?", (process_id,))


# Process Instances

def create_instance(process_id, title, description, started_by, priority="normal"):
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO process_instances (process_id,title,description,started_by,priority) VALUES (?,?,?,?,?)",
            (process_id, title, description, started_by, priority)
        )
        return cur.lastrowid


def get_instance(instance_id):
    with get_db() as conn:
        return conn.execute(
            """SELECT pi.*,
                      p.name as process_name, p.description as process_desc,
                      u.full_name as starter_name
               FROM process_instances pi
               LEFT JOIN processes p ON pi.process_id=p.id
               LEFT JOIN users u ON pi.started_by=u.id
               WHERE pi.id=?""",
            (instance_id,)
        ).fetchone()


def get_instances(user_id=None, status=None):
    with get_db() as conn:
        q = """SELECT pi.*,
                      p.name as process_name,
                      u.full_name as starter_name
               FROM process_instances pi
               LEFT JOIN processes p ON pi.process_id=p.id
               LEFT JOIN users u ON pi.started_by=u.id
               WHERE 1=1"""
        params = []
        if user_id:
            q += " AND pi.started_by=?"
            params.append(user_id)
        if status:
            q += " AND pi.status=?"
            params.append(status)
        q += " ORDER BY pi.started_at DESC"
        return conn.execute(q, params).fetchall()


def update_instance_status(instance_id, status, current_step_order=None):
    with get_db() as conn:
        if current_step_order is not None:
            conn.execute(
                "UPDATE process_instances SET status=?,current_step_order=? WHERE id=?",
                (status, current_step_order, instance_id)
            )
        else:
            conn.execute("UPDATE process_instances SET status=? WHERE id=?", (status, instance_id))


def complete_instance(instance_id):
    with get_db() as conn:
        conn.execute(
            "UPDATE process_instances SET status='completed',completed_at=datetime('now') WHERE id=?",
            (instance_id,)
        )


# Tasks

def create_task(instance_id, step_id, assigned_to, due_date):
    with get_db() as conn:
        conn.execute(
            "INSERT INTO tasks (instance_id,step_id,assigned_to,due_date) VALUES (?,?,?,?)",
            (instance_id, step_id, assigned_to, due_date)
        )


def get_task(task_id):
    with get_db() as conn:
        return conn.execute(
            """SELECT t.*,
                      ps.name as step_name, ps.description as step_desc,
                      ps.is_approval, ps.requires_document, ps.step_order,
                      pi.title as instance_title, pi.priority as instance_priority,
                      p.name as process_name,
                      u.full_name as assigned_name
               FROM tasks t
               LEFT JOIN process_steps ps ON t.step_id=ps.id
               LEFT JOIN process_instances pi ON t.instance_id=pi.id
               LEFT JOIN processes p ON pi.process_id=p.id
               LEFT JOIN users u ON t.assigned_to=u.id
               WHERE t.id=?""",
            (task_id,)
        ).fetchone()


def get_my_tasks(user_id, status=None):
    with get_db() as conn:
        q = """SELECT t.*,
                      ps.name as step_name, ps.is_approval, ps.step_order,
                      pi.title as instance_title, pi.priority as instance_priority,
                      p.name as process_name
               FROM tasks t
               LEFT JOIN process_steps ps ON t.step_id=ps.id
               LEFT JOIN process_instances pi ON t.instance_id=pi.id
               LEFT JOIN processes p ON pi.process_id=p.id
               WHERE t.assigned_to=?"""
        params = [user_id]
        if status:
            q += " AND t.status=?"
            params.append(status)
        q += " ORDER BY CASE WHEN t.due_date < datetime('now') THEN 0 ELSE 1 END, t.due_date ASC"
        return conn.execute(q, params).fetchall()


def get_tasks_for_instance(instance_id):
    with get_db() as conn:
        return conn.execute(
            """SELECT t.*,
                      ps.name as step_name, ps.step_order, ps.is_approval,
                      u.full_name as assigned_name
               FROM tasks t
               LEFT JOIN process_steps ps ON t.step_id=ps.id
               LEFT JOIN users u ON t.assigned_to=u.id
               WHERE t.instance_id=?
               ORDER BY ps.step_order""",
            (instance_id,)
        ).fetchall()


def complete_task(task_id, notes, result=""):
    with get_db() as conn:
        status = "rejected" if result == "rejected" else "completed"
        conn.execute(
            "UPDATE tasks SET status=?,notes=?,result=?,completed_at=datetime('now') WHERE id=?",
            (status, notes, result, task_id)
        )


def start_task(task_id):
    with get_db() as conn:
        conn.execute("UPDATE tasks SET status='in_progress' WHERE id=? AND status='pending'", (task_id,))


def get_tasks_by_role(role):
    with get_db() as conn:
        return conn.execute(
            """SELECT t.*,
                      ps.name as step_name, ps.step_order,
                      pi.title as instance_title, p.name as process_name
               FROM tasks t
               LEFT JOIN process_steps ps ON t.step_id=ps.id
               LEFT JOIN process_instances pi ON t.instance_id=pi.id
               LEFT JOIN processes p ON pi.process_id=p.id
               WHERE t.assigned_to IS NULL AND ps.assigned_role=? AND t.status='pending'
               ORDER BY t.created_at""",
            (role,)
        ).fetchall()


# Comments

def add_comment(task_id, user_id, content):
    with get_db() as conn:
        conn.execute("INSERT INTO comments (task_id,user_id,content) VALUES (?,?,?)",
                     (task_id, user_id, content))


def get_comments(task_id):
    with get_db() as conn:
        return conn.execute(
            "SELECT c.*,u.full_name,u.username FROM comments c LEFT JOIN users u ON c.user_id=u.id WHERE c.task_id=? ORDER BY c.created_at",
            (task_id,)
        ).fetchall()


# Documents

def save_document(instance_id, task_id, filename, file_data, file_type, file_size, uploaded_by, description=""):
    with get_db() as conn:
        conn.execute(
            "INSERT INTO documents (instance_id,task_id,filename,file_data,file_type,file_size,uploaded_by,description) VALUES (?,?,?,?,?,?,?,?)",
            (instance_id, task_id, filename, file_data, file_type, file_size, uploaded_by, description)
        )


def get_documents(instance_id):
    with get_db() as conn:
        return conn.execute(
            "SELECT d.*,u.full_name as uploader FROM documents d LEFT JOIN users u ON d.uploaded_by=u.id WHERE d.instance_id=? ORDER BY d.uploaded_at DESC",
            (instance_id,)
        ).fetchall()


def get_document(doc_id):
    with get_db() as conn:
        return conn.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()


# Audit Logs

def log_action(user_id, username, action, entity_type="", entity_id=0, details=""):
    with get_db() as conn:
        conn.execute(
            "INSERT INTO audit_logs (user_id,username,action,entity_type,entity_id,details) VALUES (?,?,?,?,?,?)",
            (user_id, username, action, entity_type, entity_id, details)
        )


def get_audit_logs(limit=100):
    with get_db() as conn:
        return conn.execute(
            "SELECT * FROM audit_logs ORDER BY timestamp DESC LIMIT ?", (limit,)
        ).fetchall()


# Statistics

def get_stats():
    with get_db() as conn:
        def scalar(query):
            row = conn.execute(query).fetchone()
            return row[0] if row else 0

        stats = {
            'total_processes':      scalar("SELECT COUNT(*) FROM processes WHERE status='active'"),
            'total_instances':      scalar("SELECT COUNT(*) FROM process_instances"),
            'running_instances':    scalar("SELECT COUNT(*) FROM process_instances WHERE status='running'"),
            'completed_instances':  scalar("SELECT COUNT(*) FROM process_instances WHERE status='completed'"),
            'total_tasks':          scalar("SELECT COUNT(*) FROM tasks"),
            'pending_tasks':        scalar("SELECT COUNT(*) FROM tasks WHERE status='pending'"),
            'overdue_tasks':        scalar("SELECT COUNT(*) FROM tasks WHERE status NOT IN ('completed','rejected') AND due_date < datetime('now')"),
            'total_users':          scalar("SELECT COUNT(*) FROM users WHERE is_active=1"),
        }
        return stats

def get_instances_by_month():
    with get_db() as conn:
        return conn.execute(
            """SELECT strftime('%Y-%m', started_at) as month, COUNT(*) as count
               FROM process_instances
               WHERE started_at >= datetime('now', '-6 months')
               GROUP BY month ORDER BY month"""
        ).fetchall()


def get_tasks_by_status():
    with get_db() as conn:
        return conn.execute(
            "SELECT status, COUNT(*) as count FROM tasks GROUP BY status"
        ).fetchall()


def get_process_performance():
    with get_db() as conn:
        return conn.execute(
            """SELECT p.name,
                      COUNT(pi.id) as total,
                      SUM(CASE WHEN pi.status='completed' THEN 1 ELSE 0 END) as completed,
                      AVG(CASE WHEN pi.status='completed'
                          THEN (julianday(pi.completed_at)-julianday(pi.started_at))
                          ELSE NULL END) as avg_days
               FROM processes p
               LEFT JOIN process_instances pi ON p.id=pi.process_id
               GROUP BY p.id ORDER BY total DESC LIMIT 10"""
        ).fetchall()


# ─────────────────────────────────────────────
# Seed Data
# ─────────────────────────────────────────────

def _seed_processes():
    """Creează cele 3 procese demo (fără a verifica sau crea utilizatori)."""
    proc_id = create_process("Cerere de Concediu",
                             "Proces de aprobare a cererilor de concediu pentru angajați", "Resurse Umane", 1)
    add_step(proc_id, "Completare Cerere", "Angajatul completează formularul de concediu", 1, "employee", None, 1, 0, 0)
    add_step(proc_id, "Aprobare Manager", "Managerul aprobă sau respinge cererea", 2, "manager", None, 2, 1, 0)
    add_step(proc_id, "Înregistrare HR", "HR înregistrează concediul în sistem", 3, "admin", None, 1, 0, 0)
    update_process(proc_id, "Cerere de Concediu",
                   "Proces de aprobare a cererilor de concediu pentru angajați", "Resurse Umane", "active")

    proc_id2 = create_process("Achiziție Echipamente",
                              "Flux de aprobare pentru achiziția de echipamente IT și birou", "Achiziții", 1)
    add_step(proc_id2, "Solicitare Achiziție", "Completarea necesarului de achiziție cu specificații", 1, "employee",
             None, 2, 0, 1)
    add_step(proc_id2, "Verificare Buget", "Managerul verifică disponibilul bugetar", 2, "manager", None, 2, 1, 0)
    add_step(proc_id2, "Aprobare Finală", "Aprobarea finală de către administrație", 3, "admin", None, 3, 1, 0)
    add_step(proc_id2, "Comandă și Recepție", "Plasarea comenzii și recepția echipamentelor", 4, "employee", None, 5, 0,
             1)
    update_process(proc_id2, "Achiziție Echipamente",
                   "Flux de aprobare pentru achiziția de echipamente IT și birou", "Achiziții", "active")

    proc_id3 = create_process("Onboarding Angajat Nou",
                              "Proces de integrare pentru noii angajați", "Resurse Umane", 1)
    add_step(proc_id3, "Pregătire Documente", "Colectarea documentelor necesare angajării", 1, "admin", None, 1, 0, 1)
    add_step(proc_id3, "Configurare Acces IT", "Crearea conturilor și accesului la sisteme", 2, "admin", None, 1, 0, 0)
    add_step(proc_id3, "Inducție Departament", "Prezentarea departamentului și echipei", 3, "manager", None, 2, 0, 0)
    add_step(proc_id3, "Confirmare Finalizare", "Confirmarea finalizării onboarding-ului", 4, "manager", None, 1, 1, 0)
    update_process(proc_id3, "Onboarding Angajat Nou",
                   "Proces de integrare pentru noii angajați", "Resurse Umane", "active")


def seed_demo_data():
    """Rulează o singură dată la primul boot — creează useri + procese demo."""
    with get_db() as conn:
        row = conn.execute("SELECT COUNT(*) FROM users").fetchone()
        if row[0] > 0:
            return

    create_user("admin", "admin@bpm.ro", "admin123", "Administrator BPM", "IT", "admin")
    create_user("manager1", "manager@bpm.ro", "manager123", "Ion Popescu", "Resurse Umane", "manager")
    create_user("employee1", "angajat1@bpm.ro", "angajat123", "Maria Ionescu", "Contabilitate", "employee")
    create_user("employee2", "angajat2@bpm.ro", "angajat123", "Andrei Constantin", "Vânzări", "employee")
    create_user("employee3", "angajat3@bpm.ro", "angajat123", "Elena Dumitrescu", "Marketing", "employee")

    _seed_processes()
    log_action(1, "admin", "Inițializare sistem cu date demo", "system", 0, "Seed data creat cu succes")

# ─────────────────────────────────────────────
# RESET APPLICATION DATA
# ─────────────────────────────────────────────

def reset_app_data():
    """
    Șterge toate datele operaționale și re-seeduiește datele demo.
    Utilizatorii și parolele sunt PĂSTRATE.
    """
    with get_db() as conn:
        conn.execute("PRAGMA foreign_keys = OFF")

        conn.execute("DELETE FROM audit_logs")
        conn.execute("DELETE FROM comments")
        conn.execute("DELETE FROM documents")
        conn.execute("DELETE FROM tasks")
        conn.execute("DELETE FROM process_instances")
        conn.execute("DELETE FROM process_steps")
        conn.execute("DELETE FROM processes")

        conn.execute("DELETE FROM invoice_history")
        conn.execute("DELETE FROM invoice_approvals")
        conn.execute("DELETE FROM invoices")

        conn.execute("DELETE FROM space_rules")
        conn.execute("DELETE FROM ecm_trash")
        conn.execute("DELETE FROM document_permissions")
        conn.execute("DELETE FROM document_metadata")
        conn.execute("DELETE FROM document_versions")
        conn.execute("DELETE FROM ecm_documents")
        conn.execute("DELETE FROM content_type_fields")
        conn.execute("DELETE FROM content_types")
        conn.execute("DELETE FROM spaces")

        for tbl in [
            "processes", "process_steps", "process_instances",
            "tasks", "comments", "documents", "audit_logs",
            "invoices", "invoice_approvals", "invoice_history",
            "spaces", "content_types", "content_type_fields",
            "ecm_documents", "document_versions", "document_metadata",
            "document_permissions", "ecm_trash", "space_rules",
        ]:
            conn.execute(f"DELETE FROM sqlite_sequence WHERE name='{tbl}'")

        conn.execute("PRAGMA foreign_keys = ON")

    _seed_processes()
    _seed_ecm_content()


# ─────────────────────────────────────────────
# INVOICE MODULE — Schema, CRUD, Workflow
# ─────────────────────────────────────────────

def init_invoice_tables():
    with get_db() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS invoices (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_number  TEXT NOT NULL,
            vendor_name     TEXT NOT NULL,
            vendor_cui      TEXT DEFAULT '',
            vendor_iban     TEXT DEFAULT '',
            invoice_date    TEXT NOT NULL,
            due_date        TEXT DEFAULT '',
            amount          REAL NOT NULL DEFAULT 0,
            vat_rate        REAL NOT NULL DEFAULT 19,
            vat_amount      REAL NOT NULL DEFAULT 0,
            total_amount    REAL NOT NULL DEFAULT 0,
            currency        TEXT DEFAULT 'RON',
            category        TEXT DEFAULT 'General',
            cost_center     TEXT DEFAULT '',
            description     TEXT DEFAULT '',
            internal_notes  TEXT DEFAULT '',
            filename        TEXT DEFAULT '',
            file_data       BLOB,
            file_type       TEXT DEFAULT '',
            file_size       INTEGER DEFAULT 0,
            status          TEXT DEFAULT 'draft',
            current_level   INTEGER DEFAULT 0,
            rejection_reason TEXT DEFAULT '',
            submitted_by    INTEGER REFERENCES users(id),
            submitted_at    TEXT,
            finalized_at    TEXT,
            created_at      TEXT DEFAULT (datetime('now')),
            updated_at      TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS invoice_approvals (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_id      INTEGER REFERENCES invoices(id) ON DELETE CASCADE,
            level           INTEGER NOT NULL,
            level_name      TEXT NOT NULL,
            role_required   TEXT NOT NULL,
            approver_id     INTEGER REFERENCES users(id),
            status          TEXT DEFAULT 'pending',
            action_date     TEXT,
            notes           TEXT DEFAULT '',
            created_at      TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS invoice_history (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_id  INTEGER REFERENCES invoices(id),
            user_id     INTEGER REFERENCES users(id),
            username    TEXT,
            action      TEXT NOT NULL,
            details     TEXT DEFAULT '',
            old_status  TEXT DEFAULT '',
            new_status  TEXT DEFAULT '',
            timestamp   TEXT DEFAULT (datetime('now'))
        );
        """)


# Invoice CRUD

def create_invoice(data: dict, submitted_by: int):
    with get_db() as conn:
        cur = conn.execute("""
            INSERT INTO invoices
              (invoice_number, vendor_name, vendor_cui, vendor_iban,
               invoice_date, due_date, amount, vat_rate, vat_amount, total_amount,
               currency, category, cost_center, description, internal_notes,
               filename, file_data, file_type, file_size, submitted_by)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            data['invoice_number'], data['vendor_name'], data.get('vendor_cui', ''),
            data.get('vendor_iban', ''), data['invoice_date'], data.get('due_date', ''),
            data['amount'], data['vat_rate'], data['vat_amount'], data['total_amount'],
            data.get('currency', 'RON'), data.get('category', 'General'),
            data.get('cost_center', ''), data.get('description', ''),
            data.get('internal_notes', ''),
            data.get('filename', ''), data.get('file_data'), data.get('file_type', ''),
            data.get('file_size', 0), submitted_by
        ))
        return cur.lastrowid


def get_invoice(invoice_id):
    with get_db() as conn:
        return conn.execute("""
            SELECT i.*, u.full_name as submitter_name, u.department as submitter_dept
            FROM invoices i LEFT JOIN users u ON i.submitted_by = u.id
            WHERE i.id = ?
        """, (invoice_id,)).fetchone()


def get_all_invoices(status=None, submitted_by=None, category=None):
    with get_db() as conn:
        q = """
            SELECT i.*, u.full_name as submitter_name
            FROM invoices i LEFT JOIN users u ON i.submitted_by = u.id
            WHERE 1=1
        """
        params = []
        if status and status != 'all':
            q += " AND i.status=?"
            params.append(status)
        if submitted_by:
            q += " AND i.submitted_by=?"
            params.append(submitted_by)
        if category:
            q += " AND i.category=?"
            params.append(category)

        q += " ORDER BY i.created_at DESC"
        return conn.execute(q, params).fetchall()


def update_invoice_meta(invoice_id, data):
    with get_db() as conn:
        conn.execute("""
            UPDATE invoices SET
              invoice_number=?, vendor_name=?, vendor_cui=?, vendor_iban=?,
              invoice_date=?, due_date=?, amount=?, vat_rate=?, vat_amount=?,
              total_amount=?, currency=?, category=?, cost_center=?,
              description=?, internal_notes=?, updated_at=datetime('now')
            WHERE id=?
        """, (
            data['invoice_number'], data['vendor_name'], data.get('vendor_cui', ''),
            data.get('vendor_iban', ''), data['invoice_date'], data.get('due_date', ''),
            data['amount'], data['vat_rate'], data['vat_amount'], data['total_amount'],
            data.get('currency', 'RON'), data.get('category', 'General'),
            data.get('cost_center', ''), data.get('description', ''),
            data.get('internal_notes', ''), invoice_id
        ))


def update_invoice_file(invoice_id, filename, file_data, file_type, file_size):
    with get_db() as conn:
        conn.execute("""
            UPDATE invoices SET filename=?, file_data=?, file_type=?, file_size=?,
            updated_at=datetime('now') WHERE id=?
        """, (filename, file_data, file_type, file_size, invoice_id))


def update_invoice_status(invoice_id, status, current_level=None, rejection_reason=''):
    with get_db() as conn:
        if current_level is not None:
            conn.execute("""
                UPDATE invoices SET status=?, current_level=?, rejection_reason=?,
                updated_at=datetime('now') WHERE id=?
            """, (status, current_level, rejection_reason, invoice_id))
        else:
            conn.execute("""
                UPDATE invoices SET status=?, rejection_reason=?,
                updated_at=datetime('now') WHERE id=?
            """, (status, rejection_reason, invoice_id))


def finalize_invoice(invoice_id, status):
    with get_db() as conn:
        conn.execute("""
            UPDATE invoices SET status=?, finalized_at=datetime('now'),
            updated_at=datetime('now') WHERE id=?
        """, (status, invoice_id))


def delete_invoice(invoice_id):
    with get_db() as conn:
        conn.execute("DELETE FROM invoice_approvals WHERE invoice_id=?", (invoice_id,))
        conn.execute("DELETE FROM invoice_history WHERE invoice_id=?", (invoice_id,))
        conn.execute("DELETE FROM invoices WHERE id=?", (invoice_id,))


# Approval Chain

def create_approval_chain(invoice_id: int, levels: list):
    with get_db() as conn:
        conn.execute("DELETE FROM invoice_approvals WHERE invoice_id=?", (invoice_id,))
        for lv in levels:
            conn.execute("""
                INSERT INTO invoice_approvals
                  (invoice_id, level, level_name, role_required)
                VALUES (?,?,?,?)
            """, (invoice_id, lv['level'], lv['level_name'], lv['role_required']))


def get_approval_chain(invoice_id):
    with get_db() as conn:
        return conn.execute("""
            SELECT ia.*, u.full_name as approver_name, u.department as approver_dept
            FROM invoice_approvals ia
            LEFT JOIN users u ON ia.approver_id = u.id
            WHERE ia.invoice_id = ?
            ORDER BY ia.level
        """, (invoice_id,)).fetchall()


def get_pending_approval_for_user(invoice_id, user_id, user_role):
    with get_db() as conn:
        return conn.execute("""
            SELECT * FROM invoice_approvals
            WHERE invoice_id=? AND status='pending'
              AND (approver_id=? OR (approver_id IS NULL AND role_required=?))
            ORDER BY level LIMIT 1
        """, (invoice_id, user_id, user_role)).fetchone()


def get_current_pending_approval(invoice_id):
    with get_db() as conn:
        return conn.execute("""
            SELECT ia.*, u.full_name as approver_name
            FROM invoice_approvals ia
            LEFT JOIN users u ON ia.approver_id=u.id
            WHERE ia.invoice_id=? AND ia.status='pending'
            ORDER BY ia.level LIMIT 1
        """, (invoice_id,)).fetchone()


def act_on_approval(approval_id, approver_id, status, notes):
    with get_db() as conn:
        conn.execute("""
            UPDATE invoice_approvals
            SET status=?, approver_id=?, notes=?, action_date=datetime('now')
            WHERE id=?
        """, (status, approver_id, notes, approval_id))


def reset_approval_chain(invoice_id):
    with get_db() as conn:
        conn.execute("""
            UPDATE invoice_approvals
            SET status='pending', approver_id=NULL, notes='', action_date=NULL
            WHERE invoice_id=?
        """, (invoice_id,))


# Invoice History

def add_invoice_history(invoice_id, user_id, username, action, details='', old_status='', new_status=''):
    with get_db() as conn:
        conn.execute("""
            INSERT INTO invoice_history
              (invoice_id, user_id, username, action, details, old_status, new_status)
            VALUES (?,?,?,?,?,?,?)
        """, (invoice_id, user_id, username, action, details, old_status, new_status))


def get_invoice_history(invoice_id):
    with get_db() as conn:
        return conn.execute("""
            SELECT ih.*, u.full_name
            FROM invoice_history ih
            LEFT JOIN users u ON ih.user_id=u.id
            WHERE ih.invoice_id=?
            ORDER BY ih.timestamp DESC
        """, (invoice_id,)).fetchall()


# Invoice Statistics

def get_invoice_stats():
    with get_db() as conn:
        def scalar(query, params=()):
            """Execută o interogare și returnează valoarea scalară (sau 0 dacă e None)."""
            row = conn.execute(query, params).fetchone()
            return row[0] if row else 0

        stats = {
            'total':        scalar("SELECT COUNT(*) FROM invoices"),
            'draft':        scalar("SELECT COUNT(*) FROM invoices WHERE status='draft'"),
            'pending':      scalar("SELECT COUNT(*) FROM invoices WHERE status IN ('submitted','in_review','returned')"),
            'approved':     scalar("SELECT COUNT(*) FROM invoices WHERE status='approved'"),
            'rejected':     scalar("SELECT COUNT(*) FROM invoices WHERE status='rejected'"),
            'total_value':  scalar("SELECT COALESCE(SUM(total_amount),0) FROM invoices WHERE status='approved'"),
            'pending_value': scalar("SELECT COALESCE(SUM(total_amount),0) FROM invoices WHERE status IN ('submitted','in_review')"),
        }
        # Pentru siguranță, transformă valorile monetare în float
        stats['total_value'] = float(stats['total_value'])
        stats['pending_value'] = float(stats['pending_value'])
        return stats

def get_invoices_by_category():
    with get_db() as conn:
        return conn.execute("""
            SELECT category, COUNT(*) as count, SUM(total_amount) as total
            FROM invoices GROUP BY category ORDER BY total DESC
        """).fetchall()


def get_invoices_awaiting_me(user_id, user_role):
    with get_db() as conn:
        return conn.execute("""
            SELECT DISTINCT i.*, u.full_name as submitter_name
            FROM invoices i
            JOIN invoice_approvals ia ON i.id = ia.invoice_id
            LEFT JOIN users u ON i.submitted_by = u.id
            WHERE i.status = 'in_review'
              AND ia.status = 'pending'
              AND (ia.approver_id = ? OR (ia.approver_id IS NULL AND ia.role_required = ?))
              AND ia.level = i.current_level
            ORDER BY i.created_at DESC
        """, (user_id, user_role)).fetchall()


# ─────────────────────────────────────────────
# ECM MODULE
# ─────────────────────────────────────────────

def init_ecm_tables():
    with get_db() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS spaces (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            parent_id   INTEGER REFERENCES spaces(id),
            name        TEXT NOT NULL,
            description TEXT DEFAULT '',
            icon        TEXT DEFAULT 'bi-folder',
            color       TEXT DEFAULT '#4f46e5',
            inherit_permissions INTEGER DEFAULT 1,
            created_by  INTEGER REFERENCES users(id),
            created_at  TEXT DEFAULT (datetime('now')),
            updated_at  TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS content_types (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT UNIQUE NOT NULL,
            description TEXT DEFAULT '',
            icon        TEXT DEFAULT 'bi-file-earmark',
            color       TEXT DEFAULT '#6c757d',
            is_active   INTEGER DEFAULT 1,
            created_at  TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS content_type_fields (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            content_type_id INTEGER REFERENCES content_types(id) ON DELETE CASCADE,
            field_name      TEXT NOT NULL,
            field_label     TEXT NOT NULL,
            field_type      TEXT DEFAULT 'text',
            field_options   TEXT DEFAULT '',
            is_required     INTEGER DEFAULT 0,
            field_order     INTEGER DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS ecm_documents (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            space_id        INTEGER REFERENCES spaces(id),
            content_type_id INTEGER REFERENCES content_types(id),
            name            TEXT NOT NULL,
            description     TEXT DEFAULT '',
            current_version INTEGER DEFAULT 1,
            is_checked_out  INTEGER DEFAULT 0,
            checked_out_by  INTEGER REFERENCES users(id),
            checked_out_at  TEXT,
            status          TEXT DEFAULT 'active',
            tags            TEXT DEFAULT '',
            linked_instance_id INTEGER REFERENCES process_instances(id),
            created_by      INTEGER REFERENCES users(id),
            created_at      TEXT DEFAULT (datetime('now')),
            updated_at      TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS document_versions (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id INTEGER REFERENCES ecm_documents(id) ON DELETE CASCADE,
            version     INTEGER NOT NULL,
            filename    TEXT NOT NULL,
            file_data   BLOB,
            file_type   TEXT DEFAULT '',
            file_size   INTEGER DEFAULT 0,
            comment     TEXT DEFAULT '',
            is_major    INTEGER DEFAULT 0,
            created_by  INTEGER REFERENCES users(id),
            created_at  TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS document_metadata (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id INTEGER REFERENCES ecm_documents(id) ON DELETE CASCADE,
            field_id    INTEGER REFERENCES content_type_fields(id),
            field_name  TEXT NOT NULL,
            field_value TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS document_permissions (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            space_id    INTEGER REFERENCES spaces(id),
            document_id INTEGER REFERENCES ecm_documents(id),
            user_id     INTEGER REFERENCES users(id),
            role        TEXT DEFAULT '',
            permission  TEXT NOT NULL,
            granted_by  INTEGER REFERENCES users(id),
            created_at  TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS ecm_trash (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            original_doc_id INTEGER,
            name            TEXT NOT NULL,
            space_id        INTEGER,
            space_name      TEXT DEFAULT '',
            deleted_by      INTEGER REFERENCES users(id),
            deleted_at      TEXT DEFAULT (datetime('now')),
            restore_data    TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS space_rules (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            space_id        INTEGER REFERENCES spaces(id) ON DELETE CASCADE,
            rule_name       TEXT NOT NULL,
            trigger_event   TEXT DEFAULT 'on_upload',
            condition_type  TEXT DEFAULT 'any',
            condition_value TEXT DEFAULT '',
            action_type     TEXT DEFAULT 'start_process',
            action_value    TEXT DEFAULT '',
            is_active       INTEGER DEFAULT 1,
            created_by      INTEGER REFERENCES users(id),
            created_at      TEXT DEFAULT (datetime('now'))
        );
        """)


# Spaces

def create_space(name, description='', parent_id=None, icon='bi-folder',
                 color='#4f46e5', created_by=None):
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO spaces (name,description,parent_id,icon,color,created_by) VALUES (?,?,?,?,?,?)",
            (name, description, parent_id, icon, color, created_by)
        )
        return cur.lastrowid


def get_space(space_id):
    with get_db() as conn:
        return conn.execute(
            "SELECT s.*, u.full_name as creator_name FROM spaces s LEFT JOIN users u ON s.created_by=u.id WHERE s.id=?",
            (space_id,)
        ).fetchone()


def get_root_spaces():
    with get_db() as conn:
        return conn.execute(
            "SELECT s.*, u.full_name as creator_name, "
            "(SELECT COUNT(*) FROM spaces c WHERE c.parent_id=s.id) as child_count, "
            "(SELECT COUNT(*) FROM ecm_documents d WHERE d.space_id=s.id AND d.status='active') as doc_count "
            "FROM spaces s LEFT JOIN users u ON s.created_by=u.id WHERE s.parent_id IS NULL ORDER BY s.name"
        ).fetchall()


def get_child_spaces(parent_id):
    with get_db() as conn:
        return conn.execute(
            "SELECT s.*, "
            "(SELECT COUNT(*) FROM spaces c WHERE c.parent_id=s.id) as child_count, "
            "(SELECT COUNT(*) FROM ecm_documents d WHERE d.space_id=s.id AND d.status='active') as doc_count "
            "FROM spaces s WHERE s.parent_id=? ORDER BY s.name",
            (parent_id,)
        ).fetchall()


def get_space_breadcrumb(space_id):
    crumbs = []
    with get_db() as conn:
        sid = space_id
        while sid:
            row = conn.execute("SELECT * FROM spaces WHERE id=?", (sid,)).fetchone()
            if not row:
                break
            crumbs.insert(0, row)
            sid = row['parent_id']
    return crumbs


def update_space(space_id, name, description, icon, color):
    with get_db() as conn:
        conn.execute(
            "UPDATE spaces SET name=?,description=?,icon=?,color=?,updated_at=datetime('now') WHERE id=?",
            (name, description, icon, color, space_id)
        )


def delete_space(space_id):
    with get_db() as conn:
        conn.execute("DELETE FROM spaces WHERE id=?", (space_id,))


def get_all_spaces_flat():
    with get_db() as conn:
        return conn.execute("SELECT * FROM spaces ORDER BY name").fetchall()


# Content Types

def get_all_content_types():
    with get_db() as conn:
        return conn.execute(
            "SELECT ct.*, (SELECT COUNT(*) FROM content_type_fields f WHERE f.content_type_id=ct.id) as field_count "
            "FROM content_types ct ORDER BY ct.name"
        ).fetchall()


def get_content_type(ct_id):
    with get_db() as conn:
        return conn.execute("SELECT * FROM content_types WHERE id=?", (ct_id,)).fetchone()


def get_content_type_fields(ct_id):
    with get_db() as conn:
        return conn.execute(
            "SELECT * FROM content_type_fields WHERE content_type_id=? ORDER BY field_order",
            (ct_id,)
        ).fetchall()


def create_content_type(name, description, icon, color):
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO content_types (name,description,icon,color) VALUES (?,?,?,?)",
            (name, description, icon, color)
        )
        return cur.lastrowid


def add_content_type_field(ct_id, field_name, field_label, field_type,
                           field_options, is_required, field_order):
    with get_db() as conn:
        conn.execute(
            "INSERT INTO content_type_fields (content_type_id,field_name,field_label,field_type,field_options,is_required,field_order) VALUES (?,?,?,?,?,?,?)",
            (ct_id, field_name, field_label, field_type, field_options, is_required, field_order)
        )


def delete_content_type_field(field_id):
    with get_db() as conn:
        conn.execute("DELETE FROM content_type_fields WHERE id=?", (field_id,))


def delete_content_type(ct_id):
    with get_db() as conn:
        conn.execute("DELETE FROM content_type_fields WHERE content_type_id=?", (ct_id,))
        conn.execute("DELETE FROM content_types WHERE id=?", (ct_id,))


# ECM Documents

def create_ecm_document(space_id, content_type_id, name, description,
                        filename, file_data, file_type, file_size,
                        created_by, tags='', linked_instance_id=None,
                        version_comment='Versiune inițială'):
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO ecm_documents (space_id,content_type_id,name,description,tags,linked_instance_id,created_by) VALUES (?,?,?,?,?,?,?)",
            (space_id, content_type_id, name, description, tags, linked_instance_id, created_by)
        )
        doc_id = cur.lastrowid
        conn.execute(
            "INSERT INTO document_versions (document_id,version,filename,file_data,file_type,file_size,comment,is_major,created_by) VALUES (?,?,?,?,?,?,?,?,?)",
            (doc_id, 1, filename, file_data, file_type, file_size, version_comment, 1, created_by)
        )
        return doc_id


def get_ecm_document(doc_id):
    with get_db() as conn:
        return conn.execute("""
            SELECT d.*,
                   s.name as space_name, s.icon as space_icon, s.color as space_color,
                   ct.name as content_type_name, ct.icon as ct_icon, ct.color as ct_color,
                   u.full_name as creator_name,
                   co.full_name as checked_out_by_name,
                   v.filename, v.file_type, v.file_size
            FROM ecm_documents d
            LEFT JOIN spaces s ON d.space_id=s.id
            LEFT JOIN content_types ct ON d.content_type_id=ct.id
            LEFT JOIN users u ON d.created_by=u.id
            LEFT JOIN users co ON d.checked_out_by=co.id
            LEFT JOIN document_versions v ON d.id=v.document_id AND d.current_version=v.version
            WHERE d.id=? AND d.status='active'
        """, (doc_id,)).fetchone()


def get_documents_in_space(space_id):
    with get_db() as conn:
        return conn.execute("""
            SELECT d.*,
                   ct.name as content_type_name, ct.icon as ct_icon, ct.color as ct_color,
                   u.full_name as creator_name,
                   v.filename, v.file_type, v.file_size
            FROM ecm_documents d
            LEFT JOIN content_types ct ON d.content_type_id=ct.id
            LEFT JOIN users u ON d.created_by=u.id
            LEFT JOIN document_versions v ON d.id=v.document_id AND d.current_version=v.version
            WHERE d.space_id=? AND d.status='active'
            ORDER BY d.updated_at DESC
        """, (space_id,)).fetchall()


# Alias for compatibility with app.py calls
get_space_documents = get_documents_in_space


def update_ecm_document_meta(doc_id, name, description, tags, content_type_id):
    with get_db() as conn:
        conn.execute(
            "UPDATE ecm_documents SET name=?,description=?,tags=?,content_type_id=?,updated_at=datetime('now') WHERE id=?",
            (name, description, tags, content_type_id, doc_id)
        )


def soft_delete_document(doc_id, deleted_by):
    with get_db() as conn:
        doc = conn.execute(
            "SELECT d.*, s.name as space_name FROM ecm_documents d LEFT JOIN spaces s ON d.space_id=s.id WHERE d.id=?",
            (doc_id,)
        ).fetchone()
        if doc:
            conn.execute(
                "INSERT INTO ecm_trash (original_doc_id,name,space_id,space_name,deleted_by,restore_data) VALUES (?,?,?,?,?,?)",
                (doc_id, doc['name'], doc['space_id'], doc['space_name'] or '',
                 deleted_by, json.dumps(dict(doc)))
            )
            conn.execute("UPDATE ecm_documents SET status='deleted',updated_at=datetime('now') WHERE id=?", (doc_id,))


def restore_document(trash_id):
    with get_db() as conn:
        t = conn.execute("SELECT * FROM ecm_trash WHERE id=?", (trash_id,)).fetchone()
        if t:
            conn.execute("UPDATE ecm_documents SET status='active',updated_at=datetime('now') WHERE id=?",
                         (t['original_doc_id'],))
            conn.execute("DELETE FROM ecm_trash WHERE id=?", (trash_id,))


def permanent_delete(trash_id):
    with get_db() as conn:
        t = conn.execute("SELECT * FROM ecm_trash WHERE id=?", (trash_id,)).fetchone()
        if t:
            conn.execute("DELETE FROM document_versions WHERE document_id=?", (t['original_doc_id'],))
            conn.execute("DELETE FROM document_metadata WHERE document_id=?", (t['original_doc_id'],))
            conn.execute("DELETE FROM document_permissions WHERE document_id=?", (t['original_doc_id'],))
            conn.execute("DELETE FROM ecm_documents WHERE id=?", (t['original_doc_id'],))
            conn.execute("DELETE FROM ecm_trash WHERE id=?", (trash_id,))


def get_trash(user_id=None, is_admin=False):
    with get_db() as conn:
        if is_admin:
            return conn.execute(
                "SELECT t.*, u.full_name as deleter_name FROM ecm_trash t LEFT JOIN users u ON t.deleted_by=u.id ORDER BY t.deleted_at DESC"
            ).fetchall()
        return conn.execute(
            "SELECT t.*, u.full_name as deleter_name FROM ecm_trash t LEFT JOIN users u ON t.deleted_by=u.id WHERE t.deleted_by=? ORDER BY t.deleted_at DESC",
            (user_id,)
        ).fetchall()


# Versions

def get_document_versions(doc_id):
    with get_db() as conn:
        return conn.execute("""
            SELECT v.*, u.full_name as creator_name
            FROM document_versions v
            LEFT JOIN users u ON v.created_by=u.id
            WHERE v.document_id=?
            ORDER BY v.version DESC
        """, (doc_id,)).fetchall()


def get_version(doc_id, version):
    with get_db() as conn:
        return conn.execute(
            "SELECT * FROM document_versions WHERE document_id=? AND version=?",
            (doc_id, version)
        ).fetchone()


def add_version(doc_id, filename, file_data, file_type, file_size,
                comment, is_major, created_by):
    with get_db() as conn:
        cur_ver = conn.execute(
            "SELECT current_version FROM ecm_documents WHERE id=?", (doc_id,)
        ).fetchone()['current_version']
        new_ver = cur_ver + 1
        conn.execute(
            "INSERT INTO document_versions (document_id,version,filename,file_data,file_type,file_size,comment,is_major,created_by) VALUES (?,?,?,?,?,?,?,?,?)",
            (doc_id, new_ver, filename, file_data, file_type, file_size, comment, is_major, created_by)
        )
        conn.execute(
            "UPDATE ecm_documents SET current_version=?,updated_at=datetime('now') WHERE id=?",
            (new_ver, doc_id)
        )
        return new_ver


# Checkout / Checkin

def checkout_document(doc_id, user_id):
    with get_db() as conn:
        conn.execute(
            "UPDATE ecm_documents SET is_checked_out=1,checked_out_by=?,checked_out_at=datetime('now') WHERE id=?",
            (user_id, doc_id)
        )


def checkin_document(doc_id, filename, file_data, file_type, file_size,
                     comment, is_major, user_id):
    new_ver = add_version(doc_id, filename, file_data, file_type, file_size,
                          comment, is_major, user_id)
    with get_db() as conn:
        conn.execute(
            "UPDATE ecm_documents SET is_checked_out=0,checked_out_by=NULL,checked_out_at=NULL,updated_at=datetime('now') WHERE id=?",
            (doc_id,)
        )
    return new_ver


def discard_checkout(doc_id):
    with get_db() as conn:
        conn.execute(
            "UPDATE ecm_documents SET is_checked_out=0,checked_out_by=NULL,checked_out_at=NULL WHERE id=?",
            (doc_id,)
        )


# Metadata

def save_document_metadata(doc_id, fields_dict):
    with get_db() as conn:
        conn.execute("DELETE FROM document_metadata WHERE document_id=?", (doc_id,))
        for fname, fvalue in fields_dict.items():
            if fvalue:
                conn.execute(
                    "INSERT INTO document_metadata (document_id,field_id,field_name,field_value) VALUES (?,NULL,?,?)",
                    (doc_id, fname, fvalue)
                )


def get_document_metadata(doc_id):
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM document_metadata WHERE document_id=?", (doc_id,)
        ).fetchall()
        return {r['field_name']: r['field_value'] for r in rows}


# Permissions

def set_permission(space_id, document_id, user_id, role, permission, granted_by):
    with get_db() as conn:
        existing = conn.execute(
            "SELECT id FROM document_permissions WHERE space_id IS ? AND document_id IS ? AND (user_id=? OR role=?)",
            (space_id, document_id, user_id, role)
        ).fetchone()
        if existing:
            conn.execute("UPDATE document_permissions SET permission=? WHERE id=?",
                         (permission, existing['id']))
        else:
            conn.execute(
                "INSERT INTO document_permissions (space_id,document_id,user_id,role,permission,granted_by) VALUES (?,?,?,?,?,?)",
                (space_id, document_id, user_id, role, permission, granted_by)
            )


def get_permissions(space_id=None, document_id=None):
    with get_db() as conn:
        return conn.execute("""
            SELECT p.*, u.full_name as user_name, u.username
            FROM document_permissions p
            LEFT JOIN users u ON p.user_id=u.id
            WHERE (p.space_id IS ? OR ? IS NULL) AND (p.document_id IS ? OR ? IS NULL)
            ORDER BY p.created_at
        """, (space_id, space_id, document_id, document_id)).fetchall()


def remove_permission(perm_id):
    with get_db() as conn:
        conn.execute("DELETE FROM document_permissions WHERE id=?", (perm_id,))


def user_has_permission(user_id, user_role, space_id, document_id, required):
    level_map = {'read': 1, 'write': 2, 'delete': 3, 'manage': 4}
    if user_role == 'admin':
        return True
    with get_db() as conn:
        perms = conn.execute("""
            SELECT permission FROM document_permissions
            WHERE (space_id=? OR document_id=?) AND (user_id=? OR role=?)
        """, (space_id, document_id, user_id, user_role)).fetchall()
        if not perms:
            return user_role in ('manager', 'admin')
        best = max(level_map.get(p['permission'], 0) for p in perms)
        return best >= level_map.get(required, 1)


# Full-text Search

def search_documents(query, space_id=None, content_type_id=None):
    with get_db() as conn:
        q = """
            SELECT d.*,
                   s.name as space_name, s.icon as space_icon,
                   ct.name as content_type_name, ct.icon as ct_icon,
                   u.full_name as creator_name,
                   v.filename, v.file_size,
                   m.field_value as meta_match
            FROM ecm_documents d
            LEFT JOIN spaces s ON d.space_id=s.id
            LEFT JOIN content_types ct ON d.content_type_id=ct.id
            LEFT JOIN users u ON d.created_by=u.id
            LEFT JOIN document_versions v ON d.id=v.document_id AND d.current_version=v.version
            LEFT JOIN document_metadata m ON d.id=m.document_id AND m.field_value LIKE ?
            WHERE d.status='active'
              AND (d.name LIKE ? OR d.description LIKE ? OR d.tags LIKE ?
                   OR v.filename LIKE ? OR m.field_value LIKE ?)
        """
        like = f'%{query}%'
        params = [like, like, like, like, like, like]

        if space_id:
            q += " AND d.space_id=?"
            params.append(space_id)
        if content_type_id:
            q += " AND d.content_type_id=?"
            params.append(content_type_id)

        q += " GROUP BY d.id ORDER BY d.updated_at DESC LIMIT 50"
        return conn.execute(q, params).fetchall()


# Space Rules

def get_space_rules(space_id):
    with get_db() as conn:
        return conn.execute(
            "SELECT * FROM space_rules WHERE space_id=? ORDER BY id", (space_id,)
        ).fetchall()


def add_space_rule(space_id, rule_name, trigger_event, condition_type,
                   condition_value, action_type, action_value, created_by):
    with get_db() as conn:
        conn.execute(
            "INSERT INTO space_rules (space_id,rule_name,trigger_event,condition_type,condition_value,action_type,action_value,created_by) VALUES (?,?,?,?,?,?,?,?)",
            (space_id, rule_name, trigger_event, condition_type,
             condition_value, action_type, action_value, created_by)
        )


def delete_space_rule(rule_id):
    with get_db() as conn:
        conn.execute("DELETE FROM space_rules WHERE id=?", (rule_id,))


def toggle_space_rule(rule_id):
    with get_db() as conn:
        conn.execute("UPDATE space_rules SET is_active=1-is_active WHERE id=?", (rule_id,))


# ECM Statistics

def get_ecm_stats():
    with get_db() as conn:
        def scalar(query, params=()):
            row = conn.execute(query, params).fetchone()
            return row[0] if row else 0

        s = {
            'total_docs':   scalar("SELECT COUNT(*) FROM ecm_documents WHERE status='active'"),
            'total_spaces': scalar("SELECT COUNT(*) FROM spaces"),
            'checked_out':  scalar("SELECT COUNT(*) FROM ecm_documents WHERE is_checked_out=1"),
            'content_types': scalar("SELECT COUNT(*) FROM content_types"),
            'trash_count':  scalar("SELECT COUNT(*) FROM ecm_trash"),
            'total_versions': scalar("SELECT COUNT(*) FROM document_versions"),
        }
        # Interogarea specială pentru dimensiunea totală
        size_row = conn.execute(
            "SELECT COALESCE(SUM(file_size),0) FROM document_versions v "
            "JOIN ecm_documents d ON v.document_id=d.id WHERE d.status='active'"
        ).fetchone()
        size_bytes = int(size_row[0]) if size_row else 0
        s['total_size_mb'] = round(size_bytes / 1024 / 1024, 2)
        return s

def get_recent_documents(limit=10):
    with get_db() as conn:
        return conn.execute("""
            SELECT d.*, s.name as space_name, ct.name as content_type_name,
                   ct.icon as ct_icon, u.full_name as creator_name,
                   v.filename, v.file_size
            FROM ecm_documents d
            LEFT JOIN spaces s ON d.space_id=s.id
            LEFT JOIN content_types ct ON d.content_type_id=ct.id
            LEFT JOIN users u ON d.created_by=u.id
            LEFT JOIN document_versions v ON d.id=v.document_id AND d.current_version=v.version
            WHERE d.status='active'
            ORDER BY d.updated_at DESC LIMIT ?
        """, (limit,)).fetchall()


# ─────────────────────────────────────────────
# ECM Seed Data
# ─────────────────────────────────────────────

def _seed_ecm_content():
    root_hr = create_space("Resurse Umane", "Documente HR", None, "bi-people-fill", "#4f46e5", 1)
    root_fin = create_space("Financiar", "Facturi, rapoarte", None, "bi-cash-stack", "#16a34a", 1)
    root_it = create_space("IT & Tehnic", "Documentație tehnică", None, "bi-cpu", "#0891b2", 1)
    root_leg = create_space("Legal & Juridic", "Contracte, acorduri", None, "bi-shield-check", "#7c3aed", 1)
    create_space("Marketing", "Materiale marketing", None, "bi-megaphone", "#ea580c", 1)

    create_space("Contracte de Muncă", "Contracte angajați", root_hr, "bi-file-person", "#4f46e5", 1)
    create_space("Fișe de Post", "Roluri și atribuții", root_hr, "bi-clipboard-check", "#6366f1", 1)
    create_space("Facturi Furnizori", "Facturi primite", root_fin, "bi-receipt", "#16a34a", 1)
    create_space("Rapoarte Lunare", "Rapoarte financiare", root_fin, "bi-bar-chart-line", "#0d9488", 1)
    create_space("Contracte Clienți", "Acorduri cu clienții", root_leg, "bi-file-earmark-text", "#7c3aed", 1)
    create_space("Proceduri Interne", "SOP-uri și proceduri", root_it, "bi-journal-code", "#0891b2", 1)

    ct_contract = create_content_type("Contract", "Contracte și acorduri legale", "bi-file-earmark-check", "#7c3aed")
    ct_invoice = create_content_type("Factură", "Facturi furnizori/clienți", "bi-receipt", "#16a34a")
    ct_report = create_content_type("Raport", "Rapoarte și analize", "bi-bar-chart-line", "#0891b2")
    create_content_type("Procedură", "SOP-uri și proceduri interne", "bi-journal-text", "#ea580c")
    create_content_type("Document HR", "Formulare și documente HR", "bi-person-badge", "#4f46e5")

    for i, (fn, fl, ft, fo, req) in enumerate([
        ("numar_contract", "Număr Contract", "text", "", 1),
        ("data_semnare", "Data Semnării", "date", "", 1),
        ("data_expirare", "Data Expirării", "date", "", 0),
        ("valoare", "Valoare (RON)", "number", "", 0),
        ("tip_contract", "Tip Contract", "select", "Prestări servicii,Furnizare bunuri,Muncă,NDA,Altele", 1),
        ("partener", "Partener/Client", "text", "", 1),
        ("cui_partener", "CUI Partener", "text", "", 0),
    ]):
        add_content_type_field(ct_contract, fn, fl, ft, fo, req, i)

    for i, (fn, fl, ft, fo, req) in enumerate([
        ("numar_factura", "Număr Factură", "text", "", 1),
        ("furnizor", "Furnizor", "text", "", 1),
        ("cui_furnizor", "CUI Furnizor", "text", "", 0),
        ("data_factura", "Data Facturii", "date", "", 1),
        ("data_scadenta", "Data Scadenței", "date", "", 0),
        ("valoare_neta", "Valoare Netă", "number", "", 1),
        ("tva", "TVA (%)", "number", "", 1),
        ("total", "Total cu TVA", "number", "", 1),
    ]):
        add_content_type_field(ct_invoice, fn, fl, ft, fo, req, i)

    for i, (fn, fl, ft, fo, req) in enumerate([
        ("perioada", "Perioada", "text", "", 1),
        ("departament", "Departament", "text", "", 0),
        ("tip_raport", "Tip Raport", "select", "Lunar,Trimestrial,Anual,Ad-hoc", 1),
        ("autor", "Autor", "text", "", 0),
    ]):
        add_content_type_field(ct_report, fn, fl, ft, fo, req, i)


def seed_ecm_data():
    with get_db() as conn:
        count = conn.execute("SELECT COUNT(*) FROM spaces").fetchone()[0]
        if count > 0:
            return
    _seed_ecm_content()

# ─────────────────────────────────────────────
# ECM WORKFLOW INTEGRATION — Funcții noi
# ─────────────────────────────────────────────

def link_ecm_document_to_instance(doc_id, instance_id):
    """Leagă un document ECM de o instanță de proces (poate fi apelată de mai multe ori)."""
    with get_db() as conn:
        conn.execute(
            "UPDATE ecm_documents SET linked_instance_id=?, updated_at=datetime('now') WHERE id=?",
            (instance_id, doc_id)
        )


def get_instances_for_ecm_document(doc_id):
    """
    Returnează toate instanțele de proces pornite din acest document ECM.
    Caută atât prin linked_instance_id cât și prin documentele atașate instanțelor.
    """
    with get_db() as conn:
        return conn.execute("""
            SELECT DISTINCT pi.*, p.name as process_name, u.full_name as starter_name
            FROM process_instances pi
            LEFT JOIN processes p ON pi.process_id = p.id
            LEFT JOIN users u ON pi.started_by = u.id
            WHERE pi.id IN (
                SELECT linked_instance_id FROM ecm_documents
                WHERE id = ? AND linked_instance_id IS NOT NULL
            )
            ORDER BY pi.started_at DESC
        """, (doc_id,)).fetchall()