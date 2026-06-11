from datetime import datetime, timedelta, timezone
import db

# BPM WORKFLOW ENGINE

def start_process_instance(process_id, title, description, started_by, priority="normal"):
    """Start a new process instance and create the first task."""
    steps = db.get_steps(process_id)
    if not steps:
        return None, "Procesul nu are etape definite."

    instance_id = db.create_instance(process_id, title, description, started_by, priority)
    _create_task_for_step(instance_id, steps[0], started_by)
    db.update_instance_status(instance_id, "running", 1)
    return instance_id, None


def _create_task_for_step(instance_id, step, fallback_user_id):
    """Create a task for a specific step, assigning to the right user."""
    assigned_to = step["assigned_user_id"]
    if not assigned_to:
        users = db.get_users_by_role(step["assigned_role"])
        assigned_to = users[0]["id"] if users else fallback_user_id
    due_date = (datetime.now(timezone.utc) + timedelta(days=step["due_days"])).strftime("%Y-%m-%d %H:%M:%S")
    db.create_task(instance_id, step["id"], assigned_to, due_date)


def advance_instance(instance_id, completed_task_id, result="approved", notes="", completed_by_id=None):
    """
    After a task is completed, advance the instance to the next step.
    Returns (success, message).
    """
    db.complete_task(completed_task_id, notes, result)

    if result == "rejected":
        db.update_instance_status(instance_id, "cancelled")
        return True, "Procesul a fost anulat din cauza respingerii."

    instance = db.get_instance(instance_id)
    if not instance:
        return False, "Instanța nu a fost găsită."

    steps = db.get_steps(instance["process_id"])
    next_steps = [s for s in steps if s["step_order"] > instance["current_step_order"]]

    if not next_steps:
        db.complete_instance(instance_id)
        return True, "Procesul a fost finalizat cu succes! 🎉"

    next_step = next_steps[0]
    _create_task_for_step(instance_id, next_step, completed_by_id or instance["started_by"])
    db.update_instance_status(instance_id, "running", next_step["step_order"])
    return True, f"Procesul a avansat la etapa: {next_step['name']}"


def get_instance_progress(instance_id):
    """Returns progress info for an instance."""
    instance = db.get_instance(instance_id)
    if not instance:
        return None

    steps   = db.get_steps(instance["process_id"])
    tasks   = db.get_tasks_for_instance(instance_id)
    total   = len(steps)
    current = instance["current_step_order"]

    if instance["status"] == "completed":
        pct = 100
    elif total == 0:
        pct = 0
    else:
        pct = min(int(((current - 1) / total) * 100), 95)

    task_map = {t["step_id"]: t for t in tasks}
    steps_with_tasks = [
        {
            "step":        step,
            "task":        task_map.get(step["id"]),
            "is_current":  step["step_order"] == current and instance["status"] == "running",
            "is_done":     task_map.get(step["id"]) and task_map[step["id"]]["status"] in ("completed",),
            "is_rejected": task_map.get(step["id"]) and task_map[step["id"]]["status"] == "rejected",
        }
        for step in steps
    ]

    return {
        "instance":     instance,
        "steps":        steps_with_tasks,
        "progress_pct": pct,
        "total_steps":  total,
        "current_step": current,
    }


def get_priority_badge(priority):
    colors = {
        "low":    ("success", "Scăzută"),
        "normal": ("primary", "Normală"),
        "high":   ("warning", "Ridicată"),
        "urgent": ("danger",  "Urgentă"),
    }
    return colors.get(priority, ("secondary", priority))


def get_status_badge(status):
    colors = {
        "draft":       ("secondary", "Ciornă"),
        "active":      ("success",   "Activ"),
        "archived":    ("dark",      "Arhivat"),
        "running":     ("primary",   "În curs"),
        "completed":   ("success",   "Finalizat"),
        "cancelled":   ("danger",    "Anulat"),
        "paused":      ("warning",   "Pausat"),
        "pending":     ("warning",   "În așteptare"),
        "in_progress": ("info",      "În progres"),
        "rejected":    ("danger",    "Respins"),
    }
    return colors.get(status, ("secondary", status))


# INVOICE WORKFLOW ENGINE (fost invoice_engine.py)
# Conditional routing based on amount thresholds,
# return-for-correction, multi-level approval

THRESHOLD_MANAGER  = 1_000    # RON
THRESHOLD_DIRECTOR = 10_000   # RON

LEVEL_DEFINITIONS = [
    {'level': 1, 'level_name': 'Contabilitate',   'role_required': 'manager'},
    {'level': 2, 'level_name': 'Manager',          'role_required': 'manager'},
    {'level': 3, 'level_name': 'Director General', 'role_required': 'admin'},
]


def build_approval_chain(total_amount: float) -> list:
    """Return the list of approval levels required for this invoice amount."""
    chain = [LEVEL_DEFINITIONS[0]]
    if total_amount >= THRESHOLD_MANAGER:
        chain.append(LEVEL_DEFINITIONS[1])
    if total_amount >= THRESHOLD_DIRECTOR:
        chain.append(LEVEL_DEFINITIONS[2])
    return chain


def submit_invoice(invoice_id: int, user_id: int, username: str) -> tuple:
    """
    Submit a draft (or returned) invoice for approval.
    Builds the conditional approval chain, sets status to in_review.
    Returns (success, message).
    """
    invoice = db.get_invoice(invoice_id)
    if not invoice:
        return False, "Factura nu a fost găsită."
    if invoice['status'] not in ('draft', 'returned'):
        return False, f"Factura nu poate fi trimisă (status curent: {invoice['status']})."
    if not invoice['filename']:
        return False, "Trebuie să atașezi fișierul facturii înainte de trimitere."

    chain = build_approval_chain(invoice['total_amount'])
    db.create_approval_chain(invoice_id, chain)
    db.update_invoice_status(invoice_id, 'in_review', current_level=chain[0]['level'])
    db.add_invoice_history(invoice_id, user_id, username,
                           'Trimisă spre aprobare',
                           f"Lanț: {' → '.join(c['level_name'] for c in chain)}",
                           invoice['status'], 'in_review')
    n   = len(chain)
    msg = f"Factura a fost trimisă spre aprobare prin {n} nivel{'e' if n > 1 else ''}."
    if invoice['total_amount'] >= THRESHOLD_DIRECTOR:
        msg += " (Sumă mare — necesită aprobare Director)"
    elif invoice['total_amount'] >= THRESHOLD_MANAGER:
        msg += " (Necesită aprobare Manager)"
    return True, msg


def approve_invoice_level(invoice_id: int, approval_id: int,
                          approver_id: int, username: str, notes: str) -> tuple:
    """
    Approve the current approval level.
    If more levels remain → advance; if last → mark invoice approved.
    Returns (success, message).
    """
    invoice = db.get_invoice(invoice_id)
    if not invoice:
        return False, "Factura nu a fost găsită."

    db.act_on_approval(approval_id, approver_id, 'approved', notes)
    chain        = db.get_approval_chain(invoice_id)
    next_pending = [lv for lv in chain if lv['status'] == 'pending']

    if next_pending:
        next_lv = next_pending[0]
        db.update_invoice_status(invoice_id, 'in_review', current_level=next_lv['level'])
        db.add_invoice_history(invoice_id, approver_id, username,
                               f"Aprobat - Nivel {invoice['current_level']}",
                               notes, 'in_review', 'in_review')
        return True, f"Nivel aprobat. ➜ Urmează: {next_lv['level_name']}"
    else:
        db.finalize_invoice(invoice_id, 'approved')
        db.add_invoice_history(invoice_id, approver_id, username,
                               'Aprobată final ✅', notes, 'in_review', 'approved')
        return True, "Factura a fost APROBATĂ complet! ✅"


def reject_invoice(invoice_id: int, approval_id: int,
                   approver_id: int, username: str, notes: str) -> tuple:
    """Reject invoice — final, cannot be resubmitted."""
    invoice = db.get_invoice(invoice_id)
    if not invoice:
        return False, "Factura nu a fost găsită."

    db.act_on_approval(approval_id, approver_id, 'rejected', notes)
    db.finalize_invoice(invoice_id, 'rejected')
    db.update_invoice_status(invoice_id, 'rejected', rejection_reason=notes)
    db.add_invoice_history(invoice_id, approver_id, username,
                           f'Respinsă ❌ - Nivel {invoice["current_level"]}',
                           notes, 'in_review', 'rejected')
    return True, "Factura a fost RESPINSĂ."


def return_invoice_for_correction(invoice_id: int, approval_id: int,
                                  approver_id: int, username: str, notes: str) -> tuple:
    """
    Return invoice to submitter for correction.
    Resets the approval chain — must be fully re-approved on resubmit.
    """
    invoice = db.get_invoice(invoice_id)
    if not invoice:
        return False, "Factura nu a fost găsită."
    if not notes.strip():
        return False, "Trebuie să specifici motivul returnării pentru corecție."

    db.act_on_approval(approval_id, approver_id, 'returned', notes)
    db.reset_approval_chain(invoice_id)
    db.update_invoice_status(invoice_id, 'returned', current_level=0, rejection_reason=notes)
    db.add_invoice_history(invoice_id, approver_id, username,
                           f'Returnată pentru corecție 🔄 - Nivel {invoice["current_level"]}',
                           notes, 'in_review', 'returned')
    return True, "Factura a fost returnată pentru corecție."


def get_user_action(invoice, user_id, user_role):
    """Returns the approval record the user can act on, or None."""
    if invoice['status'] != 'in_review':
        return None
    chain         = db.get_approval_chain(invoice['id'])
    current_level = invoice['current_level']
    for lv in chain:
        if lv['level'] == current_level and lv['status'] == 'pending':
            if lv['approver_id'] == user_id or (lv['approver_id'] is None and lv['role_required'] == user_role):
                return lv
    return None


# Status / Display Helpers

INVOICE_STATUS_MAP = {
    'draft':     ('secondary', '📝 Ciornă'),
    'in_review': ('primary',   '🔄 În Aprobare'),
    'returned':  ('warning',   '🔁 Returnată'),
    'approved':  ('success',   '✅ Aprobată'),
    'rejected':  ('danger',    '❌ Respinsă'),
}

INVOICE_CATEGORIES = [
    'Utilități', 'IT & Software', 'Servicii Profesionale',
    'Echipamente & Hardware', 'Materiale & Consumabile',
    'Transport & Logistică', 'Marketing & Publicitate',
    'Chirie & Imobile', 'Alte Cheltuieli',
]

CURRENCIES = ['RON', 'EUR', 'USD', 'GBP']
VAT_RATES  = [0, 5, 9, 19]


def invoice_status_badge(status):
    return INVOICE_STATUS_MAP.get(status, ('secondary', status))


def format_amount(amount, currency='RON'):
    return f"{amount:,.2f} {currency}"


def threshold_label(amount):
    if amount >= THRESHOLD_DIRECTOR:
        return 'danger',  f'Sumă mare (≥ {THRESHOLD_DIRECTOR:,} RON) — 3 niveluri de aprobare'
    elif amount >= THRESHOLD_MANAGER:
        return 'warning', f'Sumă medie (≥ {THRESHOLD_MANAGER:,} RON) — 2 niveluri de aprobare'
    else:
        return 'info',    f'Sumă mică (< {THRESHOLD_MANAGER:,} RON) — 1 nivel de aprobare'