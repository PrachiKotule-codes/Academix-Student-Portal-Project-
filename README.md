# Academix — AI-Powered Learning Gap Analyzer

A school **website** (not a mobile app) that shows teachers what students do
not understand, and what to teach next. Team Technet, Group 99, FY MCA
Division B, MES IMCC Pune (2026–2028). Prachi Kotule (team leader,
backend/AI/analytics) and Rohan Koli (UI/resources/doubts/charts).

**Two categories**
- **Homework** — NO marks. Only AI review + analysis for the teacher.
- **Exams** — marks + reports + analysis for the teacher.

**Golden rule:** AI only *suggests*. The teacher reviews, edits and approves
everything (including exam marks) before a student sees it.

**Stack (all free):** Python + Django + SQLite, HTML/CSS/Bootstrap 5,
Chart.js, pypdf/python-docx, Gemini API (optional) with a keyword-matching
fallback that works with no key and no internet.

---

## Setup on Windows (VS Code) — do this once in EACH folder

You will have two copies on Prachi's laptop:

```
Desktop\Academix-Team\prachi\Academix\   <- Prachi works here, port 8000
Desktop\Academix-Team\rohan\Academix\    <- Rohan works here,  port 8001
```

1. Install **Python 3.13** from python.org. Tick **"Add python.exe to PATH"**.
2. Extract `Academix.zip` into your folder so `manage.py` is inside it.
3. Open that folder in **VS Code** (File → Open Folder).
4. Open the VS Code terminal (Terminal → New Terminal) and run:

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo
```

5. Start the server — **use your own port** so both copies can run together
   without browser cookie clashes:

```powershell
# Prachi:
python manage.py runserver 127.0.0.1:8000
# Rohan:
python manage.py runserver localhost:8001
```

6. Open the address shown in the terminal in Chrome.

> Every new terminal session: run `venv\Scripts\activate` first.
> Stop the server with `Ctrl + C`.

## Demo logins (password for all: `Academix@123`)

| Role    | Username              |
|---------|-----------------------|
| Admin   | `admin`               |
| Teacher | `teacher1` (Physics 11-A), `teacher2` (Chemistry 12-A) |
| Student | `student1` … `student10` |

⚠️ Demo password only — change it before any real use
(Admin Panel → Users, or `python manage.py changepassword admin`).

Demo data: Physics 11-A, Chemistry 12-A, homework + exam with questions,
submissions in draft/submitted/evaluated/released states, resources,
doubts/FAQ and an approved revision plan.

## Optional: real Gemini AI

Without a key, Academix uses the built-in keyword-matching fallback —
the full demo still works. To use Gemini:

1. Get a free key from Google AI Studio.
2. Copy `.env.example` to a new file named `.env`.
3. Put your key in it: `GEMINI_API_KEY=your-key-here`
4. Restart the server. Never commit or share `.env`.

Only the question, model answer, expected concepts and answer text are
sent to the AI — never student names. All AI code is in
`core/ai_service.py`, so the provider can be changed in one place.

## Git — each person, in their OWN folder

Run these yourself so commits are honestly credited to the right person:

```powershell
# Prachi, inside Desktop\Academix-Team\prachi\Academix
git init
git config user.name "Prachi Kotule"
git config user.email "your-github-email@example.com"
git checkout -b prachi
git add .
git commit -m "feat: Academix initial project"

# Rohan, inside Desktop\Academix-Team\rohan\Academix
git init
git config user.name "Rohan Koli"
git config user.email "your-github-email@example.com"
git checkout -b rohan
git add .
git commit -m "feat: Academix initial project"
```

Good habits: one logical change per commit, clear messages
(`feat:`, `fix:`, `chore:`), the owner of an app creates its migrations,
and don't edit each other's files without telling first. When the team
decides to publish, push and merge into `main` on GitHub.

## Project structure

```
Academix/
  manage.py
  requirements.txt        .env.example        .gitignore
  academix/               project settings + main URLs
  core/
    models.py             User(roles), ClassRoom, Subject, Topic,
                          Assessment(homework/exam), Question,
                          Submission, Answer, Resource, Doubt, Revision*
    views.py  urls.py  forms.py  admin.py
    ai_service.py         Gemini + keyword fallback (ONE file)
    analytics.py          weak topics, 40% class gap, heatmap (plain Python)
    management/commands/seed_demo.py
    templates/            base.html (dark navy sidebar) + pages
    static/core/          style.css (palette) + app.js
  BUILD_PLAN.md           phases and who builds what
```

Colour palette: `#0A1931` sidebar · `#1A3D63` · `#4A7FA7` · `#B3CFE5` ·
`#F6FAFD` background.

## Useful commands

```powershell
python manage.py check          # sanity check
python manage.py test           # run smoke tests
python manage.py seed_demo      # (re)create demo data - safe to repeat
python manage.py createsuperuser
```

## Deployment notes (later)

Local laptop demo is the safe fallback for presentation day. Before any
hosting: set `DJANGO_DEBUG=False` and a real `DJANGO_SECRET_KEY` in `.env`,
add the host to `ALLOWED_HOSTS`, use PostgreSQL + cloud file storage, and
check the host's free plan allows outgoing calls to the Gemini API.
