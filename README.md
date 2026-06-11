# 🏢 FlowMaster BPM — Business Process Management System

Aplicație completă de tip BPM (Business Process Management) construită cu **Python + Flask + SQLite + Bootstrap 5**, de nivel academic.

---

## 🚀 Pornire Rapidă (Linux / WSL)

```bash
# 1. Navigare în folderul proiectului
cd /home/daniel/projects/BPM

# 2. Activare mediu virtual (existent)
source .venv/bin/activate

# 3. Instalare dependențe
pip install -r requirements.txt

# 4. Pornire aplicație
python app.py

# 5. Deschide în browser
http://localhost:5000
```

## 👤 Conturi Demo

| Utilizator | Parolă | Rol |
|---|---|---|
| `admin` | `admin123` | Administrator |
| `manager1` | `manager123` | Manager |
| `employee1` | `angajat123` | Angajat |
| `employee2` | `angajat123` | Angajat |
| `employee3` | `angajat123` | Angajat |

---

## 🗂️ Structura Proiectului

```
bpm_app/
├── app.py              ← Server Flask + toate rutele HTTP
├── db.py               ← Strat bază de date (SQLite, CRUD complet)
├── engine.py           ← Motor de execuție procese (workflow engine)
├── bpm.db              ← Baza de date SQLite (se generează automat)
├── requirements.txt
└── templates/
    ├── base.html           ← Layout principal cu sidebar
    ├── login.html
    ├── register.html
    ├── dashboard.html      ← KPI-uri și activitate recentă
    ├── processes.html      ← Catalog procese
    ├── process_form.html   ← Creare/editare proces + designer etape
    ├── process_detail.html ← Detalii proces + flux vizual
    ├── start_instance.html ← Pornire instanță nouă
    ├── instances.html      ← Lista instanțelor
    ├── instance_detail.html← Tracking progres + documente
    ├── my_tasks.html       ← Sarcinile utilizatorului curent
    ├── task_detail.html    ← Detalii sarcină + aprobare/respingere
    ├── reports.html        ← Rapoarte cu grafice (Chart.js)
    ├── admin.html          ← Panou administrare + jurnal audit
    ├── edit_user.html      ← Editare utilizator
    └── profile.html        ← Profil personal
```

---

## ✨ Funcționalități Implementate

### Gestiunea Proceselor
- ✅ Creare / editare / ștergere procese BPM
- ✅ Designer vizual pentru etape (drag configurare)
- ✅ Categorii procese (HR, Financiar, IT, etc.)
- ✅ Statusuri: Ciornă → Activ → Arhivat

### Execuție Procese (Workflow Engine)
- ✅ Pornire instanțe cu titlu, descriere și prioritate
- ✅ Avansare automată între etape
- ✅ Etape de aprobare (Approve / Reject)
- ✅ Anulare instanță cu motiv
- ✅ Finalizare automată când toate etapele sunt complete
- ✅ Tracker de progres vizual (procent + flux etape)

### Gestiunea Sarcinilor
- ✅ Alocare automată sarcini pe rol sau utilizator specific
- ✅ Termene limită configurabile (zile)
- ✅ Detecție sarcini expirate (overdue)
- ✅ Tranziții: Pending → În Progres → Finalizat/Respins
- ✅ Note și comentarii pe sarcini

### Documente
- ✅ Upload documente per instanță/sarcină
- ✅ Download documente
- ✅ Metadate: tip fișier, dimensiune, uploader, dată

### Raportare & Analiză
- ✅ Dashboard cu KPI-uri live
- ✅ Grafic instanțe pe luni (bar chart)
- ✅ Distribuție sarcini pe status (donut chart)
- ✅ Tabel performanță procese cu rată succes și durată medie

### Administrare
- ✅ Gestiune utilizatori (creare, editare, dezactivare)
- ✅ Roluri: Administrator / Manager / Angajat
- ✅ Jurnal de audit complet (cine, ce, când)
- ✅ Reset parole

### Securitate
- ✅ Parole cu PBKDF2-SHA256 + salt random
- ✅ Sesiuni Flask cu cheie secretă
- ✅ Decoratori `login_required` și `role_required`
- ✅ Validare acces la sarcini (doar responsabilul)
- ✅ Foreign key constraints în SQLite

---

## 📐 Arhitectură

```
Browser ←→ Flask (app.py)
              ├── db.py          [Data Layer - SQLite]
              ├── engine.py      [Business Logic - Workflow]
              └── templates/     [View Layer - Jinja2 + Bootstrap 5]
```

**Stack tehnic:**
- Backend: Python 3.10+ / Flask 3.x
- Baza de date: SQLite (sqlite3 built-in)
- Frontend: Bootstrap 5.3 + Bootstrap Icons + Chart.js 4
- Autentificare: Session-based cu PBKDF2 hashing
- Template engine: Jinja2

---

## 🎓 Procese Demo Incluse

1. **Cerere de Concediu** — 3 etape: Completare → Aprobare Manager → Înregistrare HR
2. **Achiziție Echipamente** — 4 etape: Solicitare → Verificare Buget → Aprobare → Recepție
3. **Onboarding Angajat Nou** — 4 etape: Documente → Acces IT → Inducție → Confirmare
